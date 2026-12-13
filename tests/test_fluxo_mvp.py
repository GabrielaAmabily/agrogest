"""Fluxos HTTP reais do MVP e regressões da entrega final."""
from datetime import date
from decimal import Decimal

import pytest

from models import db, Usuario, Fornecedor, Entrega
from conftest import criar_usuario, autenticar


def test_cadastro_login_e_logout(app, client):
    assert client.get("/cadastro").status_code == 200
    resposta = client.post("/cadastro", data={
        "nome": "Fornecedor Novo", "email": "novo@teste.local",
        "senha": "SenhaNova123!", "confirmar_senha": "SenhaNova123!"
    })
    assert resposta.status_code == 302
    usuario = Usuario.query.filter_by(email="novo@teste.local").one()
    assert usuario.perfil == "fornecedor"
    assert usuario.senha_hash != "SenhaNova123!"
    assert client.post("/login", data={
        "email": usuario.email, "senha": "errada"
    }).status_code == 200
    assert client.post("/login", data={
        "email": usuario.email, "senha": "SenhaNova123!"
    }).status_code == 302
    assert client.get("/minhas-entregas").status_code == 200
    assert client.post("/logout").status_code == 302
    assert client.get("/perfil").status_code == 302


@pytest.mark.parametrize("tipo", ["proprietario", "fornecedor"])
def test_perfil_altera_dados_e_senha(app, client, tipo):
    usuario = criar_usuario(tipo, "Nome Antigo", "antigo@teste.local")
    autenticar(client, usuario)
    assert client.get("/perfil").status_code == 200
    resposta = client.post("/perfil", data={
        "nome": "Novo Nome", "email": " NOVO@teste.local ",
        "senha_atual": "SenhaDeTeste123!",
        "nova_senha": "OutraSenha123!", "confirmar_nova_senha": "OutraSenha123!",
        "perfil": "proprietario" if tipo == "fornecedor" else "fornecedor"
    })
    assert resposta.status_code == 302
    db.session.refresh(usuario)
    assert usuario.nome == "Novo Nome"
    assert usuario.email == "novo@teste.local"
    assert usuario.perfil == tipo
    assert usuario.verificar_senha("OutraSenha123!")
    assert not usuario.verificar_senha("SenhaDeTeste123!")


def test_perfil_bloqueia_senha_errada_email_duplicado_e_confirmacao(app, client):
    usuario = criar_usuario("fornecedor", "Nome Original", "original@teste.local")
    criar_usuario("fornecedor", "Outra Pessoa", "ocupado@teste.local")
    autenticar(client, usuario)
    base = {"nome": "Nome Modificado", "email": "novo@teste.local",
            "senha_atual": "SenhaDeTeste123!", "nova_senha": "",
            "confirmar_nova_senha": ""}
    for dados in [
        dict(base, senha_atual="incorreta"),
        dict(base, email="ocupado@teste.local"),
        dict(base, nova_senha="OutraSenha123!", confirmar_nova_senha="diferente"),
    ]:
        assert client.post("/perfil", data=dados).status_code == 200
        db.session.refresh(usuario)
        assert usuario.nome == "Nome Original"
        assert usuario.email == "original@teste.local"
        assert usuario.verificar_senha("SenhaDeTeste123!")


def test_perfil_edita_nome_sem_trocar_senha(app, client):
    usuario = criar_usuario("fornecedor", "Nome Original", "perfil@teste.local")
    autenticar(client, usuario)
    assert client.post("/perfil", data={
        "nome": "Nome Atualizado", "email": usuario.email,
        "senha_atual": "SenhaDeTeste123!", "nova_senha": "",
        "confirmar_nova_senha": ""
    }).status_code == 302
    db.session.refresh(usuario)
    assert usuario.nome == "Nome Atualizado"
    assert usuario.verificar_senha("SenhaDeTeste123!")


def test_fluxo_fornecedor_entrega_crud(app, client):
    dono = criar_usuario("proprietario", "Proprietario", "dono@teste.local")
    autenticar(client, dono)
    assert client.post("/fornecedores/novo", data={
        "nome": "Fornecedor A", "cpf_cnpj": "", "telefone": ""
    }).status_code == 302
    fornecedor = Fornecedor.query.one()
    dados = {
        "fornecedor_id": fornecedor.id, "data": date.today().isoformat(),
        "quantidade_caixas": 10, "valor_unitario": "25.00", "observacoes": ""
    }
    assert client.post("/entregas/nova", data=dados).status_code == 302
    entrega = Entrega.query.one()
    id_entrega = entrega.id
    assert entrega.valor_total == Decimal("250.00")
    assert client.get("/entregas").status_code == 200
    assert client.post(f"/entregas/{id_entrega}/editar", data=dict(
        dados, quantidade_caixas=12
    )).status_code == 302
    db.session.refresh(entrega)
    assert entrega.valor_total == Decimal("300.00")
    assert client.get(f"/entregas/{id_entrega}/excluir").status_code == 405
    assert client.post(f"/entregas/{id_entrega}/excluir").status_code == 302
    assert Entrega.query.count() == 0
    assert Fornecedor.query.count() == 1


def test_exclusao_protege_entrega_paga_e_perfil(app, client):
    dono = criar_usuario("proprietario", "Proprietario", "dono@teste.local")
    usuario = criar_usuario("fornecedor", "Fornecedor", "forn@teste.local")
    fornecedor = Fornecedor(nome="Fornecedor A", usuario_id=usuario.id)
    db.session.add(fornecedor)
    db.session.flush()
    entrega = Entrega(fornecedor_id=fornecedor.id, data=date.today(),
                      quantidade_caixas=1, valor_unitario=Decimal("20"),
                      situacao="paga")
    db.session.add(entrega)
    db.session.commit()
    id_entrega = entrega.id
    autenticar(client, usuario)
    assert client.post(f"/entregas/{id_entrega}/excluir").status_code == 403
    autenticar(client, dono)
    assert client.post(f"/entregas/{id_entrega}/excluir").status_code == 302
    assert Entrega.query.count() == 1


def test_csrf_bloqueia_post_sem_token(app, client):
    usuario = criar_usuario("fornecedor", "Fornecedor", "csrf@teste.local")
    autenticar(client, usuario)
    app.config["WTF_CSRF_ENABLED"] = True
    assert client.post("/perfil", data={"nome": "Alterado"}).status_code == 400


def test_pagamento_pdf_e_bloqueio_de_edicao(app, client):
    dono = criar_usuario("proprietario", "Proprietario", "financeiro@teste.local")
    autenticar(client, dono)
    fornecedor = Fornecedor(nome="Fornecedor Pagamento")
    db.session.add(fornecedor)
    db.session.flush()
    entrega = Entrega(fornecedor_id=fornecedor.id, data=date.today(),
                      quantidade_caixas=10, valor_unitario=Decimal("25.00"))
    db.session.add(entrega)
    db.session.commit()
    id_entrega = entrega.id
    assert client.get("/pagamentos").status_code == 200
    resposta = client.post("/pagamentos/confirmar", data={
        "entrega_ids": str(id_entrega), "situacao": "nao_paga"
    })
    assert resposta.status_code == 302
    db.session.refresh(entrega)
    assert entrega.situacao == "paga"
    assert client.post(f"/entregas/{id_entrega}/editar", data={
        "fornecedor_id": fornecedor.id, "data": date.today().isoformat(),
        "quantidade_caixas": 99, "valor_unitario": "25.00", "observacoes": ""
    }).status_code == 302
    db.session.refresh(entrega)
    assert entrega.quantidade_caixas == 10
    resposta = client.get("/pagamentos/pdf?situacao=paga")
    assert resposta.status_code == 200
    assert resposta.mimetype == "application/pdf"
    assert resposta.data.startswith(b"%PDF-")


def test_portal_isola_historico_entre_fornecedores(app, client):
    conta_a = criar_usuario("fornecedor", "Conta A", "contaa@teste.local")
    conta_b = criar_usuario("fornecedor", "Conta B", "contab@teste.local")
    fornecedor_a = Fornecedor(nome="Fornecedor A", usuario_id=conta_a.id)
    fornecedor_b = Fornecedor(nome="Fornecedor B", usuario_id=conta_b.id)
    db.session.add_all([fornecedor_a, fornecedor_b])
    db.session.flush()
    db.session.add_all([
        Entrega(fornecedor_id=fornecedor_a.id, data=date.today(),
                quantidade_caixas=2, valor_unitario=Decimal("25.00"),
                observacoes="MARCADOR-EXCLUSIVO-A"),
        Entrega(fornecedor_id=fornecedor_b.id, data=date.today(),
                quantidade_caixas=3, valor_unitario=Decimal("30.00"),
                observacoes="MARCADOR-EXCLUSIVO-B"),
    ])
    db.session.commit()
    autenticar(client, conta_a)
    resposta = client.get("/minhas-entregas")
    assert resposta.status_code == 200
    assert b"50,00" in resposta.data
    assert b"90,00" not in resposta.data
    assert client.get("/entregas").status_code == 403
    autenticar(client, conta_b)
    resposta = client.get("/minhas-entregas")
    assert resposta.status_code == 200
    assert b"90,00" in resposta.data
    assert b"50,00" not in resposta.data
