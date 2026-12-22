import os

# Los clientes de test usan Host «testserver» (TestClient) y «test» (httpx).
# Se permiten solo durante los tests; antes de importar main.
os.environ.setdefault("ADRIA_ALLOWED_HOSTS", "testserver,test")
