"""Testes com as rotas reais e um banco SQLite temporário por teste."""
import importlib.util
import sys
from pathlib import Path

import pytest
from flask import g

from models import db, Usuario


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("AGROGEST_SECRET_KEY", "chave-apenas-para-testes")
    monkeypatch.setenv("AGROGEST_DATABASE_URI", f"sqlite:///{tmp_path / 'teste.db'}")
    arquivo = Path(__file__).resolve().parents[1] / "app.py"
    spec = importlib.util.spec_from_file_location("agrogest_app_teste", arquivo)
    modulo = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, modulo)
    spec.loader.exec_module(modulo)
    aplicativo = modulo.app
    aplicativo.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    with aplicativo.app_context():
        yield aplicativo
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def criar_usuario(perfil, nome, email):
    usuario = Usuario(
        nome=nome,
        email=email,
        perfil=perfil
    )

    usuario.definir_senha("SenhaDeTeste123!")

    db.session.add(usuario)
    db.session.commit()

    return usuario


def autenticar(client, usuario):
    # Login somente dentro do cliente de teste.
    # Não existe rota pública de teste.
    with client.session_transaction() as sessao:
        sessao["_user_id"] = str(usuario.id)
        sessao["_fresh"] = True
    # O contexto de app permanece ativo para consultas ao banco no teste.
    # Limpa o usuário em cache ao alternar a conta da sessão.
    g.pop("_login_user", None)
