"""Lectura y escritura del formato .pkt de Cisco Packet Tracer (versión 5 en adelante).

Formato (documentado públicamente por el proyecto pka2xml):
  XML -> qCompress (4 bytes de longitud big-endian + zlib) -> XOR (n - i)
      -> Twofish/EAX (clave 0x89*16, nonce 0x10*16, etiqueta de 16 bytes al final)
      -> orden inverso con XOR (n - i*n).

Solo se usa para los archivos de laboratorio que genera ADRIA (interoperabilidad);
no trata los .pka de actividades evaluadas.
"""

import struct
import zlib

# --------------------------------------------------------------------------- Twofish

_T = (
    (
        (0x8, 0x1, 0x7, 0xD, 0x6, 0xF, 0x3, 0x2, 0x0, 0xB, 0x5, 0x9, 0xE, 0xC, 0xA, 0x4),
        (0xE, 0xC, 0xB, 0x8, 0x1, 0x2, 0x3, 0x5, 0xF, 0x4, 0xA, 0x6, 0x7, 0x0, 0x9, 0xD),
        (0xB, 0xA, 0x5, 0xE, 0x6, 0xD, 0x9, 0x0, 0xC, 0x8, 0xF, 0x3, 0x2, 0x4, 0x7, 0x1),
        (0xD, 0x7, 0xF, 0x4, 0x1, 0x2, 0x6, 0xE, 0x9, 0xB, 0x3, 0x0, 0x8, 0x5, 0xC, 0xA),
    ),
    (
        (0x2, 0x8, 0xB, 0xD, 0xF, 0x7, 0x6, 0xE, 0x3, 0x1, 0x9, 0x4, 0x0, 0xA, 0xC, 0x5),
        (0x1, 0xE, 0x2, 0xB, 0x4, 0xC, 0x3, 0x7, 0x6, 0xD, 0xA, 0x5, 0xF, 0x9, 0x0, 0x8),
        (0x4, 0xC, 0x7, 0x5, 0x1, 0x6, 0x9, 0xA, 0x0, 0xE, 0xD, 0x8, 0x2, 0xB, 0x3, 0xF),
        (0xB, 0x9, 0x5, 0x1, 0xC, 0x3, 0xD, 0xE, 0x6, 0x4, 0x7, 0xF, 0x2, 0x0, 0x8, 0xA),
    ),
)


def _ror4(x: int, n: int) -> int:
    return ((x >> n) | (x << (4 - n))) & 0xF


def _make_q(t) -> list[int]:
    table = []
    for x in range(256):
        a0, b0 = x >> 4, x & 0xF
        a1 = a0 ^ b0
        b1 = (a0 ^ _ror4(b0, 1) ^ (8 * a0)) & 0xF
        a2, b2 = t[0][a1], t[1][b1]
        a3 = a2 ^ b2
        b3 = (a2 ^ _ror4(b2, 1) ^ (8 * a2)) & 0xF
        table.append((t[3][b3] << 4) | t[2][a3])
    return table


Q0, Q1 = _make_q(_T[0]), _make_q(_T[1])

MDS = ((0x01, 0xEF, 0x5B, 0x5B), (0x5B, 0xEF, 0xEF, 0x01), (0xEF, 0x5B, 0x01, 0xEF), (0xEF, 0x01, 0xEF, 0x5B))
RS = (
    (0x01, 0xA4, 0x55, 0x87, 0x5A, 0x58, 0xDB, 0x9E),
    (0xA4, 0x56, 0x82, 0xF3, 0x1E, 0xC6, 0x68, 0xE5),
    (0x02, 0xA1, 0xFC, 0xC1, 0x47, 0xAE, 0x3D, 0x19),
    (0xA4, 0x55, 0x87, 0x5A, 0x58, 0xDB, 0x9E, 0x03),
)
M32 = 0xFFFFFFFF


def _gf_mul(a: int, b: int, poly: int) -> int:
    result = 0
    while b:
        if b & 1:
            result ^= a
        a <<= 1
        if a & 0x100:
            a ^= poly
        b >>= 1
    return result


_MDS_TABLE = [[[_gf_mul(MDS[row][col], x, 0x169) for x in range(256)] for col in range(4)] for row in range(4)]


def _rol(x: int, n: int) -> int:
    return ((x << n) | (x >> (32 - n))) & M32


def _ror(x: int, n: int) -> int:
    return ((x >> n) | (x << (32 - n))) & M32


def _bytes_of(word: int) -> list[int]:
    return [(word >> (8 * i)) & 0xFF for i in range(4)]


def _h(x: int, key_words: list[int]) -> int:
    """Función h de Twofish para claves de 128 bits (k = 2)."""
    y = _bytes_of(x)
    l0, l1 = _bytes_of(key_words[0]), _bytes_of(key_words[1])
    y = [
        Q1[Q0[Q0[y[0]] ^ l1[0]] ^ l0[0]],
        Q0[Q0[Q1[y[1]] ^ l1[1]] ^ l0[1]],
        Q1[Q1[Q0[y[2]] ^ l1[2]] ^ l0[2]],
        Q0[Q1[Q1[y[3]] ^ l1[3]] ^ l0[3]],
    ]
    out = 0
    for row in range(4):
        value = 0
        for col in range(4):
            value ^= _MDS_TABLE[row][col][y[col]]
        out |= value << (8 * row)
    return out


class Twofish128:
    def __init__(self, key: bytes):
        if len(key) != 16:
            raise ValueError("Solo se admiten claves de 128 bits.")
        words = list(struct.unpack("<4I", key))
        even, odd = [words[0], words[2]], [words[1], words[3]]
        sbox_words = []
        for i in range(2):
            chunk = key[8 * i:8 * i + 8]
            value = 0
            for row in range(4):
                byte = 0
                for col in range(8):
                    byte ^= _gf_mul(RS[row][col], chunk[col], 0x14D)
                value |= byte << (8 * row)
            sbox_words.append(value)
        self.s = [sbox_words[1], sbox_words[0]]
        self.k = []
        rho = 0x01010101
        for i in range(20):
            a = _h((2 * i * rho) & M32, even)
            b = _rol(_h(((2 * i + 1) * rho) & M32, odd), 8)
            self.k.append((a + b) & M32)
            self.k.append(_rol((a + 2 * b) & M32, 9))
        # g(X) = h(X, S) precalculado por byte para acelerar.
        s0, s1 = _bytes_of(self.s[0]), _bytes_of(self.s[1])
        self._g = [[0] * 256 for _ in range(4)]
        q_chain = (
            lambda v: Q1[Q0[Q0[v] ^ s1[0]] ^ s0[0]],
            lambda v: Q0[Q0[Q1[v] ^ s1[1]] ^ s0[1]],
            lambda v: Q1[Q1[Q0[v] ^ s1[2]] ^ s0[2]],
            lambda v: Q0[Q1[Q1[v] ^ s1[3]] ^ s0[3]],
        )
        for col in range(4):
            for v in range(256):
                y = q_chain[col](v)
                self._g[col][v] = sum(_MDS_TABLE[row][col][y] << (8 * row) for row in range(4))

    def _gfun(self, x: int) -> int:
        g = self._g
        return g[0][x & 0xFF] ^ g[1][(x >> 8) & 0xFF] ^ g[2][(x >> 16) & 0xFF] ^ g[3][x >> 24]

    def encrypt_block(self, block: bytes) -> bytes:
        k = self.k
        r = [w ^ k[i] for i, w in enumerate(struct.unpack("<4I", block))]
        for rnd in range(16):
            f0 = self._gfun(r[0])
            f1 = self._gfun(_rol(r[1], 8))
            t0 = (f0 + f1 + k[2 * rnd + 8]) & M32
            t1 = (f0 + 2 * f1 + k[2 * rnd + 9]) & M32
            r2 = _ror(r[2] ^ t0, 1)
            r3 = _rol(r[3], 1) ^ t1
            r = [r2, r3, r[0], r[1]]
        out = [r[(i + 2) % 4] ^ k[i + 4] for i in range(4)]
        return struct.pack("<4I", *out)


# --------------------------------------------------------------------------- EAX


def _dbl(block: bytes) -> bytes:
    value = int.from_bytes(block, "big") << 1
    if value >> 128:
        value = (value ^ 0x87) & ((1 << 128) - 1)
    return value.to_bytes(16, "big")


def _xor(a: bytes, b: bytes) -> bytes:
    return bytes(x ^ y for x, y in zip(a, b))


def _cmac(cipher: Twofish128, data: bytes) -> bytes:
    l_block = cipher.encrypt_block(bytes(16))
    k1 = _dbl(l_block)
    k2 = _dbl(k1)
    if data and len(data) % 16 == 0:
        last = _xor(data[-16:], k1)
        body = data[:-16]
    else:
        tail = data[len(data) - len(data) % 16:] if data else b""
        last = _xor(tail + b"\x80" + bytes(15 - len(tail)), k2)
        body = data[:len(data) - len(tail)]
    state = bytes(16)
    for i in range(0, len(body), 16):
        state = cipher.encrypt_block(_xor(state, body[i:i + 16]))
    return cipher.encrypt_block(_xor(state, last))


def _omac(cipher: Twofish128, tweak: int, data: bytes) -> bytes:
    return _cmac(cipher, bytes(15) + bytes([tweak]) + data)


def _ctr(cipher: Twofish128, counter: bytes, data: bytes) -> bytes:
    value = int.from_bytes(counter, "big")
    out = bytearray(len(data))
    for i in range(0, len(data), 16):
        stream = cipher.encrypt_block(value.to_bytes(16, "big"))
        chunk = data[i:i + 16]
        out[i:i + len(chunk)] = _xor(chunk, stream)
        value = (value + 1) & ((1 << 128) - 1)
    return bytes(out)


def eax_encrypt(key: bytes, nonce: bytes, plaintext: bytes) -> bytes:
    cipher = Twofish128(key)
    n = _omac(cipher, 0, nonce)
    h = _omac(cipher, 1, b"")
    ciphertext = _ctr(cipher, n, plaintext)
    tag = _xor(_xor(n, h), _omac(cipher, 2, ciphertext))
    return ciphertext + tag


def eax_decrypt(key: bytes, nonce: bytes, data: bytes) -> bytes:
    cipher = Twofish128(key)
    ciphertext, tag = data[:-16], data[-16:]
    n = _omac(cipher, 0, nonce)
    h = _omac(cipher, 1, b"")
    if _xor(_xor(n, h), _omac(cipher, 2, ciphertext)) != tag:
        raise ValueError("El archivo .pkt está dañado o no es de Packet Tracer 5 o posterior.")
    return _ctr(cipher, n, ciphertext)


# --------------------------------------------------------------------------- .pkt

KEY = bytes([0x89] * 16)
NONCE = bytes([0x10] * 16)


def decode(data: bytes) -> bytes:
    """Bytes de un .pkt -> XML."""
    n = len(data)
    stage1 = bytes(data[n - 1 - i] ^ ((n - i * n) & 0xFF) for i in range(n))
    stage2 = eax_decrypt(KEY, NONCE, stage1)
    m = len(stage2)
    stage3 = bytes(b ^ ((m - i) & 0xFF) for i, b in enumerate(stage2))
    size = struct.unpack(">I", stage3[:4])[0]
    xml = zlib.decompress(stage3[4:])
    if len(xml) != size:
        raise ValueError("Tamaño descomprimido inesperado en el .pkt.")
    return xml


def encode(xml: bytes) -> bytes:
    """XML -> bytes de un .pkt."""
    stage3 = struct.pack(">I", len(xml)) + zlib.compress(xml, 9)
    m = len(stage3)
    stage2 = bytes(b ^ ((m - i) & 0xFF) for i, b in enumerate(stage3))
    stage1 = eax_encrypt(KEY, NONCE, stage2)
    n = len(stage1)
    out = bytearray(n)
    for i in range(n):
        out[n - 1 - i] = stage1[i] ^ ((n - i * n) & 0xFF)
    return bytes(out)
