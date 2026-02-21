import os
import sqlite3
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

DB_FILE = "assistencia.db"


def _configure_tcl_tk_paths() -> None:
    """Tenta corrigir ambientes Windows onde o Tcl/Tk não foi localizado automaticamente."""
    if not sys.platform.startswith("win"):
        return

    base = sys.base_prefix
    candidates = [
        (os.path.join(base, "tcl", "tcl8.6"), os.path.join(base, "tcl", "tk8.6")),
        (os.path.join(base, "lib", "tcl8.6"), os.path.join(base, "lib", "tk8.6")),
        (os.path.join(base, "tcl", "tcl8.7"), os.path.join(base, "tcl", "tk8.7")),
        (os.path.join(base, "lib", "tcl8.7"), os.path.join(base, "lib", "tk8.7")),
    ]

    for tcl_path, tk_path in candidates:
        if os.path.exists(tcl_path) and "TCL_LIBRARY" not in os.environ:
            os.environ["TCL_LIBRARY"] = tcl_path
        if os.path.exists(tk_path) and "TK_LIBRARY" not in os.environ:
            os.environ["TK_LIBRARY"] = tk_path


class Database:
    def __init__(self, path: str = DB_FILE):
        self.path = path
        self._init_db()

    def _connect(self):
        conn = sqlite3.connect(self.path)
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _ensure_column(self, conn: sqlite3.Connection, table: str, column: str, sql_type: str, default_expr: str):
        columns = {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        if column not in columns:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {sql_type} NOT NULL DEFAULT {default_expr}")

    def _init_db(self):
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT
                );

                CREATE TABLE IF NOT EXISTS clients (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    phone TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS products (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    unit_price REAL NOT NULL DEFAULT 0,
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
                    unit_price REAL NOT NULL DEFAULT 0,
                    FOREIGN KEY(os_number) REFERENCES service_orders(os_number) ON DELETE CASCADE,
                    FOREIGN KEY(product_id) REFERENCES products(id)
                );
                """
            )
            # Migração simples para bases antigas.
            self._ensure_column(conn, "products", "unit_price", "REAL", "0")
            self._ensure_column(conn, "service_order_items", "unit_price", "REAL", "0")

    def set_setting(self, key: str, value: str):
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    def get_setting(self, key: str) -> str | None:
        with self._connect() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
            return row[0] if row else None

    def add_client(self, name: str, phone: str):
        with self._connect() as conn:
            conn.execute("INSERT INTO clients(name, phone) VALUES(?, ?)", (name, phone))

    def list_clients(self):
        with self._connect() as conn:
            return conn.execute("SELECT id, name, phone FROM clients ORDER BY name").fetchall()

    def add_product(self, name: str, unit_price: float):
        with self._connect() as conn:
            conn.execute("INSERT INTO products(name, unit_price) VALUES(?, ?)", (name, unit_price))

    def list_products(self):
        with self._connect() as conn:
            return conn.execute("SELECT id, name, unit_price FROM products ORDER BY name").fetchall()

    def create_service_order(self, client_id: int, items: list[tuple[int, int, float]]) -> int:
        with self._connect() as conn:
            cursor = conn.execute("INSERT INTO service_orders(client_id) VALUES(?)", (client_id,))
            os_number = cursor.lastrowid
            for product_id, quantity, unit_price in items:
                conn.execute(
                    "INSERT INTO service_order_items(os_number, product_id, quantity, unit_price) VALUES(?, ?, ?, ?)",
                    (os_number, product_id, quantity, unit_price),
                )
            return os_number


@dataclass
class ReceiptItem:
    name: str
    quantity: int
    unit_price: float

    @property
    def total(self) -> float:
        return self.quantity * self.unit_price


@dataclass
class ReceiptData:
    os_number: int
    created_at: str
    client_name: str
    client_phone: str
    items: list[ReceiptItem]
    header_image_path: str | None = None

    @property
    def grand_total(self) -> float:
        return sum(item.total for item in self.items)


class ThermalPrinter:
    def _build_text(self, data: ReceiptData) -> str:
        lines = [
            "JBB AFIACOES",
            "SERVICO PROFISSIONAL",
            f"OS: {data.os_number}  DATA: {data.created_at}",
            f"CLIENTE: {data.client_name}",
            f"FONE: {data.client_phone}",
            "=" * 42,
            "QTD DESCRICAO            V.UNIT   V.TOTAL",
            "-" * 42,
        ]
        for item in data.items:
            item_name = item.name[:18]
            lines.append(f"{item.quantity:>3} {item_name:<18} {item.unit_price:>7.2f} {item.total:>9.2f}")
        lines.extend(
            [
                "-" * 42,
                f"TOTAL{'':<24}R$ {data.grand_total:>9.2f}",
                "\n",
            ]
        )
        return "\n".join(lines)

    def print_two_copies(self, data: ReceiptData):
        text = self._build_text(data)
        with tempfile.NamedTemporaryFile("w", delete=False, suffix=".txt", encoding="utf-8") as tmp:
            tmp.write(text)
            text_path = tmp.name

        try:
            if sys.platform.startswith("linux") or sys.platform == "darwin":
                # Sempre impressora padrão (sem -d).
                if data.header_image_path and os.path.exists(data.header_image_path):
                    subprocess.run(["lp", "-n", "2", data.header_image_path], check=True)
                subprocess.run(["lp", "-n", "2", text_path], check=True)
            elif sys.platform.startswith("win"):
                if data.header_image_path and os.path.exists(data.header_image_path):
                    os.startfile(data.header_image_path, "print")
                    os.startfile(data.header_image_path, "print")
                os.startfile(text_path, "print")
                os.startfile(text_path, "print")
            else:
                raise RuntimeError("Sistema operacional não suportado para impressão automática.")
        except Exception as exc:
            raise RuntimeError(
                f"Não foi possível imprimir automaticamente: {exc}. "
                f"Arquivo do cupom salvo em: {text_path}"
            )


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Controle de OS - Assistência")
        self.geometry("980x670")

        self.db = Database()
        self.printer = ThermalPrinter()

        self.selected_items: list[tuple[int, str, int, float]] = []
        self.clients_map: dict[str, int] = {}
        self.products_map: dict[str, tuple[int, float]] = {}
        self.header_image_path = self.db.get_setting("header_image")
        self.header_preview_img = None

        self._build_ui()
        self._refresh_all()
        self._refresh_header_preview()

    def _build_ui(self):
        notebook = ttk.Notebook(self)
        notebook.pack(fill="both", expand=True, padx=10, pady=10)

        self.clients_tab = ttk.Frame(notebook)
        self.products_tab = ttk.Frame(notebook)
        self.os_tab = ttk.Frame(notebook)

        notebook.add(self.clients_tab, text="Clientes")
        notebook.add(self.products_tab, text="Produtos")
        notebook.add(self.os_tab, text="Cupom/OS")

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

        ttk.Label(frame, text="Valor unitário (R$)").grid(row=0, column=1, padx=(15, 0), sticky="w")
        self.product_price_entry = ttk.Entry(frame, width=14)
        self.product_price_entry.grid(row=1, column=1, padx=(15, 0), sticky="w")

        ttk.Button(frame, text="Salvar produto", command=self._save_product).grid(row=1, column=2, padx=20)

        self.products_tree = ttk.Treeview(frame, columns=("id", "name", "unit_price"), show="headings", height=20)
        self.products_tree.heading("id", text="ID")
        self.products_tree.heading("name", text="Produto")
        self.products_tree.heading("unit_price", text="V.Unit")
        self.products_tree.column("id", width=80)
        self.products_tree.column("name", width=420)
        self.products_tree.column("unit_price", width=120, anchor="e")
        self.products_tree.grid(row=2, column=0, columnspan=3, sticky="nsew", pady=(20, 0))

        frame.rowconfigure(2, weight=1)
        frame.columnconfigure(0, weight=1)

    def _build_os_tab(self):
        frame = ttk.Frame(self.os_tab, padding=12)
        frame.pack(fill="both", expand=True)

        ttk.Label(frame, text="Cliente").grid(row=0, column=0, sticky="w")
        self.client_combo = ttk.Combobox(frame, state="readonly", width=50)
        self.client_combo.grid(row=1, column=0, sticky="w", padx=(0, 10))

        ttk.Button(frame, text="Selecionar imagem de cabeçalho", command=self._choose_header_image).grid(
            row=1, column=1, sticky="w"
        )
        self.header_status_lbl = ttk.Label(frame, text="Sem imagem")
        self.header_status_lbl.grid(row=1, column=2, sticky="w", padx=(10, 0))

        self.header_preview = ttk.Label(frame)
        self.header_preview.grid(row=2, column=0, columnspan=3, pady=(8, 12), sticky="w")

        ttk.Label(frame, text="Produto").grid(row=3, column=0, pady=(4, 0), sticky="w")
        self.product_combo = ttk.Combobox(frame, state="readonly", width=35)
        self.product_combo.grid(row=4, column=0, sticky="w")

        ttk.Label(frame, text="Qtd").grid(row=3, column=1, pady=(4, 0), sticky="w")
        self.qty_spin = tk.Spinbox(frame, from_=1, to=999, width=5)
        self.qty_spin.grid(row=4, column=1, sticky="w")

        ttk.Button(frame, text="Adicionar item", command=self._add_item_to_order).grid(row=4, column=2, padx=12, sticky="w")

        self.items_tree = ttk.Treeview(
            frame,
            columns=("product", "qty", "unit_price", "line_total"),
            show="headings",
            height=12,
        )
        self.items_tree.heading("product", text="Descrição")
        self.items_tree.heading("qty", text="Qtd")
        self.items_tree.heading("unit_price", text="V.Unit")
        self.items_tree.heading("line_total", text="V.Total")
        self.items_tree.column("product", width=340)
        self.items_tree.column("qty", width=90, anchor="center")
        self.items_tree.column("unit_price", width=110, anchor="e")
        self.items_tree.column("line_total", width=110, anchor="e")
        self.items_tree.grid(row=5, column=0, columnspan=3, sticky="nsew", pady=(20, 0))

        self.total_label = ttk.Label(frame, text="TOTAL: R$ 0,00", font=("TkDefaultFont", 11, "bold"))
        self.total_label.grid(row=6, column=2, sticky="e", pady=(8, 0))

        ttk.Button(frame, text="Remover item selecionado", command=self._remove_selected_item).grid(
            row=6, column=0, pady=(8, 0), sticky="w"
        )
        ttk.Button(frame, text="Gerar cupom e imprimir (2 vias)", command=self._save_and_print_os).grid(
            row=7, column=2, pady=(12, 0), sticky="e"
        )

        frame.rowconfigure(5, weight=1)
        frame.columnconfigure(0, weight=1)

    def _refresh_all(self):
        self._refresh_clients()
        self._refresh_products()
        self._refresh_combos()

    def _format_money(self, value: float) -> str:
        return f"{value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

    def _parse_price(self, raw: str) -> float:
        clean = raw.strip().replace("R$", "").replace(" ", "").replace(".", "").replace(",", ".")
        return float(clean)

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
        price_raw = self.product_price_entry.get().strip()
        if not name:
            messagebox.showwarning("Atenção", "Informe o nome do produto/serviço.")
            return
        try:
            unit_price = self._parse_price(price_raw)
        except Exception:
            messagebox.showwarning("Atenção", "Informe um valor unitário válido. Ex: 15,90")
            return

        self.db.add_product(name, unit_price)
        self.product_name_entry.delete(0, tk.END)
        self.product_price_entry.delete(0, tk.END)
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
        for product_id, name, unit_price in self.db.list_products():
            self.products_tree.insert("", tk.END, values=(product_id, name, self._format_money(unit_price)))

    def _refresh_combos(self):
        clients = self.db.list_clients()
        products = self.db.list_products()

        self.clients_map = {f"{name} ({phone})": cid for cid, name, phone in clients}
        self.products_map = {name: (pid, unit_price) for pid, name, unit_price in products}

        self.client_combo["values"] = list(self.clients_map.keys())
        self.product_combo["values"] = list(self.products_map.keys())

    def _choose_header_image(self):
        path = filedialog.askopenfilename(
            title="Selecione o cabeçalho",
            filetypes=[("Imagens", "*.png *.gif *.ppm *.pgm"), ("Todos os arquivos", "*.*")],
        )
        if not path:
            return
        self.header_image_path = path
        self.db.set_setting("header_image", path)
        self._refresh_header_preview()

    def _refresh_header_preview(self):
        if self.header_image_path and os.path.exists(self.header_image_path):
            try:
                self.header_preview_img = tk.PhotoImage(file=self.header_image_path)
                self.header_preview.configure(image=self.header_preview_img, text="")
                self.header_status_lbl.configure(text=os.path.basename(self.header_image_path))
                return
            except Exception:
                self.header_status_lbl.configure(text="Imagem selecionada (sem preview)")
        self.header_preview.configure(image="", text="")
        self.header_status_lbl.configure(text="Sem imagem")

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

        product_id, unit_price = self.products_map[selected_product]
        self.selected_items.append((product_id, selected_product, qty, unit_price))
        self._render_selected_items()

    def _render_selected_items(self):
        for row in self.items_tree.get_children():
            self.items_tree.delete(row)
        total = 0.0
        for _, product_name, qty, unit_price in self.selected_items:
            line_total = qty * unit_price
            total += line_total
            self.items_tree.insert(
                "",
                tk.END,
                values=(product_name, qty, self._format_money(unit_price), self._format_money(line_total)),
            )
        self.total_label.configure(text=f"TOTAL: R$ {self._format_money(total)}")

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
            messagebox.showwarning("Atenção", "Adicione ao menos um item.")
            return

        client_id = self.clients_map[client_label]
        db_items = [(product_id, qty, unit_price) for product_id, _, qty, unit_price in self.selected_items]
        os_number = self.db.create_service_order(client_id, db_items)

        client_name = client_label.split(" (")[0]
        client_phone = client_label.split("(")[-1].replace(")", "")
        receipt_items = [ReceiptItem(name=name, quantity=qty, unit_price=unit_price) for _, name, qty, unit_price in self.selected_items]
        data = ReceiptData(
            os_number=os_number,
            created_at=datetime.now().strftime("%d/%m/%Y %H:%M"),
            client_name=client_name,
            client_phone=client_phone,
            items=receipt_items,
            header_image_path=self.header_image_path,
        )

        try:
            self.printer.print_two_copies(data)
            messagebox.showinfo("Sucesso", f"OS {os_number} salva e enviada para impressão padrão em 2 vias.")
        except RuntimeError as exc:
            messagebox.showwarning(
                "OS salva com aviso",
                f"OS {os_number} foi salva, porém houve problema na impressão.\n\n{exc}",
            )

        self.selected_items.clear()
        self._render_selected_items()


if __name__ == "__main__":
    _configure_tcl_tk_paths()
    try:
        app = App()
        app.mainloop()
    except tk.TclError as exc:
        msg = (
            "Erro ao iniciar a interface gráfica (Tcl/Tk).\n"
            "No Windows, isso normalmente indica instalação incompleta do Python/Tk.\n\n"
            "Como corrigir:\n"
            "1) Reinstale o Python pelo instalador oficial (python.org).\n"
            "2) Marque a opção Tcl/Tk and IDLE no instalador.\n"
            "3) Evite usar instalação embutida/zip do Python para este app.\n"
            "4) Teste no terminal: py -m tkinter\n\n"
            f"Detalhe técnico: {exc}"
        )
        print(msg)
        try:
            messagebox.showerror("Falha ao iniciar interface", msg)
        except Exception:
            pass
        raise SystemExit(1)
