# App desktop de Ordem de Serviço (OS)

Aplicação desktop em **Python + Tkinter + SQLite** para assistência técnica.

## Funcionalidades

- Cadastro de **clientes** (nome e telefone).
- Cadastro de **produtos/serviços**.
- Abertura de **OS com número sequencial único** (auto incremento no banco).
- Inclusão de múltiplos itens por OS com quantidade.
- Ao clicar em **"Imprimir OS (2 vias)"**:
  - a OS é salva no banco de dados SQLite;
  - o comprovante é enviado para impressão térmica em duas vias (`lp -n 2` em Linux/macOS).

## Banco de dados

O arquivo `assistencia.db` é criado automaticamente na primeira execução, com as tabelas:

- `clients`
- `products`
- `service_orders`
- `service_order_items`

## Como executar

Pré-requisito: Python 3.10+

```bash
python3 app.py
```

## Observações sobre impressão térmica

- Em Linux/macOS, a aplicação usa o comando do sistema `lp`.
- No Windows, é utilizado fallback com `os.startfile(..., "print")` em duas chamadas.
- Caso a impressão automática falhe, a OS permanece salva e a aplicação informa o caminho do arquivo `.txt` gerado.
