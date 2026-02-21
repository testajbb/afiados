import os
import sqlite3
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime
import tkinter as tk
from tkinter import messagebox, ttk

DB_FILE = "assistencia.db"


class Database:
    def __init__(self, path: str = DB_FILE):
        self.path = path
        self._init_db()

    def _connect(self):
        conn = sqlite3.connect(self.path)
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _init_db(self):
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS clients (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    phone TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS products (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS service_orders (
                    os_number INTEGER PRIMARY KEY AUTOINCREMENT,
                    client_id INTEGER NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(client_id) REFERENCES clients(id)
                );

                CREATE TABLE IF NOT EXISTS service_order_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    os_number INTEGER NOT NULL,
                    product_id INTEGER NOT NULL,
                    quantity INTEGER NOT NULL,
                    FOREIGN KEY(os_number) REFERENCES service_orders(os_number) ON DELETE CASCADE,
                    FOREIGN KEY(product_id) REFERENCES products(id)
                );
                """
            )

    def add_client(self, name: str, phone: str):
        with self._connect() as conn:
            conn.execute("INSERT INTO clients(name, phone) VALUES(?, ?)", (name, phone))

    def list_clients(self):
        with self._connect() as conn:
            return conn.execute("SELECT id, name, phone FROM clients ORDER BY name").fetchall()

    def add_product(self, name: str):
        with self._connect() as conn:
            conn.execute("INSERT INTO products(name) VALUES(?)", (name,))

    def list_products(self):
        with self._connect() as conn:
            return conn.execute("SELECT id, name FROM products ORDER BY name").fetchall()

    def create_service_order(self, client_id: int, items: list[tuple[int, int]]) -> int:
        with self._connect() as conn:
            cursor = conn.execute("INSERT INTO service_orders(client_id) VALUES(?)", (client_id,))
            os_number = cursor.lastrowid
            for product_id, quantity in items:
                conn.execute(
                    "INSERT INTO service_order_items(os_number, product_id, quantity) VALUES(?, ?, ?)",
                    (os_number, product_id, quantity),
                )
            return os_number


@dataclass
class ReceiptData:
    os_number: int
    created_at: str
    client_name: str
    client_phone: str
    items: list[tuple[str, int]]


class ThermalPrinter:
    def __init__(self, printer_name: str | None = None):
        self.printer_name = printer_name

    def _build_text(self, data: ReceiptData) -> str:
        lines = [
            "*** ORDEM DE SERVICO ***",
            f"OS: {data.os_number}",
            f"Data: {data.created_at}",
            "-" * 32,
            f"Cliente: {data.client_name}",
            f"Telefone: {data.client_phone}",
            "-" * 32,
            "Itens:",
        ]
        for name, qty in data.items:
            lines.append(f"- {name} x{qty}")
        lines.extend([
            "-" * 32,
            "Assinatura: __________________",
            "\n",
        ])
        return "\n".join(lines)

    def print_two_copies(self, data: ReceiptData):
        text = self._build_text(data)
        with tempfile.NamedTemporaryFile("w", delete=False, suffix=".txt", encoding="utf-8") as tmp:
            tmp.write(text)
            temp_path = tmp.name

        try:
            if sys.platform.startswith("linux"):
                cmd = ["lp", "-n", "2", temp_path]
                if self.printer_name:
                    cmd = ["lp", "-d", self.printer_name, "-n", "2", temp_path]
                subprocess.run(cmd, check=True)
            elif sys.platform == "darwin":
                cmd = ["lp", "-n", "2", temp_path]
                if self.printer_name:
                    cmd = ["lp", "-d", self.printer_name, "-n", "2", temp_path]
                subprocess.run(cmd, check=True)
            elif sys.platform.startswith("win"):
                # Fallback simples sem dependências externas.
                os.startfile(temp_path, "print")
                os.startfile(temp_path, "print")
            else:
                raise RuntimeError("Sistema operacional não suportado para impressão automática.")
        except Exception as exc:
            raise RuntimeError(
                f"Não foi possível imprimir automaticamente: {exc}. "
                f"Arquivo do comprovante salvo em: {temp_path}"
            )


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Controle de OS - Assistência")
        self.geometry("900x620")

        self.db = Database()
        self.printer = ThermalPrinter()

        self.selected_items: list[tuple[int, str, int]] = []
        self.clients_map: dict[str, int] = {}
        self.products_map: dict[str, int] = {}

        self._build_ui()
        self._refresh_all()

    def _build_ui(self):
        notebook = ttk.Notebook(self)
        notebook.pack(fill="both", expand=True, padx=10, pady=10)

        self.clients_tab = ttk.Frame(notebook)
        self.products_tab = ttk.Frame(notebook)
        self.os_tab = ttk.Frame(notebook)

        notebook.add(self.clients_tab, text="Clientes")
        notebook.add(self.products_tab, text="Produtos")
        notebook.add(self.os_tab, text="Nova OS")

        self._build_clients_tab()
        self._build_products_tab()
        self._build_os_tab()

    def _build_clients_tab(self):
        frame = ttk.Frame(self.clients_tab, padding=12)
        frame.pack(fill="both", expand=True)

        ttk.Label(frame, text="Nome do cliente").grid(row=0, column=0, sticky="w")
        self.client_name_entry = ttk.Entry(frame, width=40)
        self.client_name_entry.grid(row=1, column=0, sticky="w")

        ttk.Label(frame, text="Telefone").grid(row=0, column=1, padx=(20, 0), sticky="w")
        self.client_phone_entry = ttk.Entry(frame, width=20)
        self.client_phone_entry.grid(row=1, column=1, padx=(20, 0), sticky="w")

        ttk.Button(frame, text="Salvar cliente", command=self._save_client).grid(row=1, column=2, padx=20)

        self.clients_tree = ttk.Treeview(frame, columns=("id", "name", "phone"), show="headings", height=18)
        self.clients_tree.heading("id", text="ID")
        self.clients_tree.heading("name", text="Nome")
        self.clients_tree.heading("phone", text="Telefone")
        self.clients_tree.column("id", width=60)
        self.clients_tree.column("name", width=300)
        self.clients_tree.column("phone", width=150)
        self.clients_tree.grid(row=2, column=0, columnspan=3, sticky="nsew", pady=(20, 0))

        frame.rowconfigure(2, weight=1)
        frame.columnconfigure(0, weight=1)

    def _build_products_tab(self):
        frame = ttk.Frame(self.products_tab, padding=12)
        frame.pack(fill="both", expand=True)

        ttk.Label(frame, text="Nome do produto/serviço").grid(row=0, column=0, sticky="w")
        self.product_name_entry = ttk.Entry(frame, width=40)
        self.product_name_entry.grid(row=1, column=0, sticky="w")

        ttk.Button(frame, text="Salvar produto", command=self._save_product).grid(row=1, column=1, padx=20)

        self.products_tree = ttk.Treeview(frame, columns=("id", "name"), show="headings", height=20)
        self.products_tree.heading("id", text="ID")
        self.products_tree.heading("name", text="Produto")
        self.products_tree.column("id", width=80)
        self.products_tree.column("name", width=420)
        self.products_tree.grid(row=2, column=0, columnspan=2, sticky="nsew", pady=(20, 0))

        frame.rowconfigure(2, weight=1)
        frame.columnconfigure(0, weight=1)

    def _build_os_tab(self):
        frame = ttk.Frame(self.os_tab, padding=12)
        frame.pack(fill="both", expand=True)

        ttk.Label(frame, text="Cliente").grid(row=0, column=0, sticky="w")
        self.client_combo = ttk.Combobox(frame, state="readonly", width=50)
        self.client_combo.grid(row=1, column=0, sticky="w", padx=(0, 10))

        ttk.Label(frame, text="Produto").grid(row=2, column=0, pady=(20, 0), sticky="w")
        self.product_combo = ttk.Combobox(frame, state="readonly", width=35)
        self.product_combo.grid(row=3, column=0, sticky="w")

        ttk.Label(frame, text="Qtd").grid(row=2, column=1, pady=(20, 0), sticky="w")
        self.qty_spin = tk.Spinbox(frame, from_=1, to=999, width=5)
        self.qty_spin.grid(row=3, column=1, sticky="w")

        ttk.Button(frame, text="Adicionar item", command=self._add_item_to_order).grid(row=3, column=2, padx=12)

        self.items_tree = ttk.Treeview(frame, columns=("product", "qty"), show="headings", height=12)
        self.items_tree.heading("product", text="Item")
        self.items_tree.heading("qty", text="Quantidade")
        self.items_tree.column("product", width=380)
        self.items_tree.column("qty", width=100, anchor="center")
        self.items_tree.grid(row=4, column=0, columnspan=3, sticky="nsew", pady=(20, 0))

        ttk.Button(frame, text="Remover item selecionado", command=self._remove_selected_item).grid(
            row=5, column=0, pady=(10, 0), sticky="w"
        )
        ttk.Button(frame, text="Imprimir OS (2 vias)", command=self._save_and_print_os).grid(
            row=5, column=2, pady=(10, 0), sticky="e"
        )

        frame.rowconfigure(4, weight=1)
        frame.columnconfigure(0, weight=1)

    def _refresh_all(self):
        self._refresh_clients()
        self._refresh_products()
        self._refresh_combos()

    def _save_client(self):
        name = self.client_name_entry.get().strip()
        phone = self.client_phone_entry.get().strip()
        if not name or not phone:
            messagebox.showwarning("Atenção", "Informe nome e telefone do cliente.")
            return

        self.db.add_client(name, phone)
        self.client_name_entry.delete(0, tk.END)
        self.client_phone_entry.delete(0, tk.END)
        self._refresh_clients()
        self._refresh_combos()

    def _save_product(self):
        name = self.product_name_entry.get().strip()
        if not name:
            messagebox.showwarning("Atenção", "Informe o nome do produto/serviço.")
            return

        self.db.add_product(name)
        self.product_name_entry.delete(0, tk.END)
        self._refresh_products()
        self._refresh_combos()

    def _refresh_clients(self):
        for item in self.clients_tree.get_children():
            self.clients_tree.delete(item)
        for client_id, name, phone in self.db.list_clients():
            self.clients_tree.insert("", tk.END, values=(client_id, name, phone))

    def _refresh_products(self):
        for item in self.products_tree.get_children():
            self.products_tree.delete(item)
        for product_id, name in self.db.list_products():
            self.products_tree.insert("", tk.END, values=(product_id, name))

    def _refresh_combos(self):
        clients = self.db.list_clients()
        products = self.db.list_products()

        self.clients_map = {f"{name} ({phone})": cid for cid, name, phone in clients}
        self.products_map = {name: pid for pid, name in products}

        self.client_combo["values"] = list(self.clients_map.keys())
        self.product_combo["values"] = list(self.products_map.keys())

    def _add_item_to_order(self):
        selected_product = self.product_combo.get().strip()
        if not selected_product:
            messagebox.showwarning("Atenção", "Selecione um produto.")
            return

        try:
            qty = int(self.qty_spin.get())
            if qty <= 0:
                raise ValueError
        except ValueError:
            messagebox.showwarning("Atenção", "Quantidade inválida.")
            return

        product_id = self.products_map[selected_product]
        self.selected_items.append((product_id, selected_product, qty))
        self._render_selected_items()

    def _render_selected_items(self):
        for row in self.items_tree.get_children():
            self.items_tree.delete(row)
        for _, product_name, qty in self.selected_items:
            self.items_tree.insert("", tk.END, values=(product_name, qty))

    def _remove_selected_item(self):
        selected = self.items_tree.selection()
        if not selected:
            return
        index = self.items_tree.index(selected[0])
        self.selected_items.pop(index)
        self._render_selected_items()

    def _save_and_print_os(self):
        client_label = self.client_combo.get().strip()
        if not client_label:
            messagebox.showwarning("Atenção", "Selecione um cliente.")
            return
        if not self.selected_items:
            messagebox.showwarning("Atenção", "Adicione ao menos um item na OS.")
            return

        client_id = self.clients_map[client_label]
        db_items = [(product_id, qty) for product_id, _, qty in self.selected_items]
        os_number = self.db.create_service_order(client_id, db_items)

        client_name = client_label.split(" (")[0]
        client_phone = client_label.split("(")[-1].replace(")", "")
        receipt_items = [(name, qty) for _, name, qty in self.selected_items]
        data = ReceiptData(
            os_number=os_number,
            created_at=datetime.now().strftime("%d/%m/%Y %H:%M"),
            client_name=client_name,
            client_phone=client_phone,
            items=receipt_items,
        )

        try:
            self.printer.print_two_copies(data)
            messagebox.showinfo("Sucesso", f"OS {os_number} salva e enviada para impressão em 2 vias.")
        except RuntimeError as exc:
            messagebox.showwarning(
                "OS salva com aviso",
                f"OS {os_number} foi salva, porém houve problema na impressão.\n\n{exc}",
            )

        self.selected_items.clear()
        self._render_selected_items()


if __name__ == "__main__":
    app = App()
    app.mainloop()
