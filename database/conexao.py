import os

import psycopg
from dotenv import load_dotenv


load_dotenv()


def conectar():
    database_url = os.getenv("DATABASE_URL")
    if database_url:
        return psycopg.connect(database_url)

    parametros = {
        "host": os.getenv("DB_HOST"),
        "port": os.getenv("DB_PORT"),
        "dbname": os.getenv("DB_NAME"),
        "user": os.getenv("DB_USER"),
        "password": os.getenv("DB_PASSWORD"),
    }

    sslmode = os.getenv("DB_SSLMODE")
    if sslmode:
        parametros["sslmode"] = sslmode

    return psycopg.connect(**parametros)
