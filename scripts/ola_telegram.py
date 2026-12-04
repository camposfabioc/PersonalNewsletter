"""Envia uma mensagem de teste ao leitor usando o .env (verificação manual do passo 1.2).

Uso: .venv/bin/python scripts/ola_telegram.py
"""

from dotenv import load_dotenv

from personalnewsletter.telegram import Botao, Telegram, escapar

load_dotenv()
bot = Telegram.do_ambiente()
ids = bot.enviar(
    "<b>Teste do cliente</b> 🧪\n\n"
    f"HTML escapado: {escapar('Spurs <3 & Chelsea > 2')}\n"
    "Link sem prévia: https://www.espn.com\n\n"
    "Os botões abaixo ainda não fazem nada (passo 3.2).",
    teclado=[[Botao("1", "teste:1"), Botao("2", "teste:2"), Botao("3", "teste:3")]],
)
ids += bot.enviar("E esta segunda mensagem chega <i>silenciosa</i>.", silenciosa=True)
print("enviadas:", ids)
