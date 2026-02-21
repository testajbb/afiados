# App desktop de Ordem de Serviço (OS)

Aplicação desktop em **Python + Tkinter + SQLite** para geração rápida de cupom/OS em assistência técnica.

## Funcionalidades

- Cadastro de **clientes** (nome e telefone).
- Cadastro de **produtos/serviços** com **valor unitário**.
- Geração de **OS com número sequencial único** (auto incremento no banco).
- Inclusão de múltiplos itens por OS com quantidade e totalização automática.
- Seleção de **imagem de cabeçalho** (ex.: logo da empresa) para sair junto na impressão.
- Ao clicar em **"Gerar cupom e imprimir (2 vias)"**:
  - a OS é salva no banco de dados SQLite;
  - impressão enviada para a **impressora padrão do sistema**, em 2 vias.

## Banco de dados

O arquivo `assistencia.db` é criado automaticamente na primeira execução.

Tabelas:
- `settings`
- `clients`
- `products` (com campo `unit_price`)
- `service_orders`
- `service_order_items` (com campo `unit_price` gravado no momento da OS)

## Como executar

Pré-requisito: Python 3.10+

### Windows

```powershell
py app.py
```

> Alternativas: `python app.py` ou `python3 app.py` (dependendo da instalação).

### Linux/macOS

```bash
python3 app.py
```

## Impressão em 2 vias

- O app sempre usa a **impressora padrão**.
- Linux/macOS: usa `lp -n 2`.
- Windows: usa `os.startfile(..., "print")` duas vezes.
- Se falhar a impressão, a OS fica salva no banco e o caminho do arquivo de cupom é informado.

## Observação sobre imagem de cabeçalho

- O preview da imagem usa `tk.PhotoImage`, que tem melhor suporte para `PNG/GIF/PPM/PGM`.
- Mesmo se o preview falhar para um formato específico, o caminho da imagem ainda é salvo e tentado na impressão.

## Troubleshooting (Windows)

Se aparecer erro como `Can't find a usable init.tcl`, o problema não é do banco nem do app: é da instalação do Python/Tk.

Passos recomendados:
1. Reinstale o Python pelo instalador oficial do [python.org](https://www.python.org/downloads/windows/).
2. Garanta que o componente **Tcl/Tk and IDLE** esteja marcado.
3. No terminal, valide com:
   ```powershell
   py -m tkinter
   ```
   Se abrir uma janelinha de teste do Tk, o ambiente está OK.
4. Depois execute novamente:
   ```powershell
   py app.py
   ```
