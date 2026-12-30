"""Planilla de lo pedido a cada proveedor."""
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

COLUMNS = (("Proveedor", 26), ("Pedido N°", 11), ("Producto", 36), ("Marca", 16), ("Características", 30),
           ("Cantidad", 10), ("Estado", 13), ("¿Ya se pidió?", 15))


def write(path, orders):
    book = Workbook()
    sheet = book.active
    sheet.title = "Pedidos"
    sheet.append([f"Pedidos a proveedores · {datetime.now():%d/%m/%Y %H:%M}"])
    sheet["A1"].font = Font(bold=True, size=14)
    sheet.append([name for name, _ in COLUMNS])
    for i, (_, width) in enumerate(COLUMNS):
        letter = "ABCDEFGH"[i]
        sheet.column_dimensions[letter].width = width
        cell = sheet[f"{letter}2"]
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F2937")
    for o in sorted(orders, key=lambda o: ((o["supplier"] or "~").lower(), o["id"])):
        for line in o["lines"]:
            quantity = line["quantity"] if line["quantity"] is not None else "-"
            sheet.append([o["supplier"] or "Sin proveedor", o["id"], line["description"], line["brand"],
                          line["specs"], quantity, "Enviado" if o["status"] == "enviado" else "Sin enviar",
                          "SÍ" if o["asked"] else "NO"])
            for cell in sheet[sheet.max_row]:
                if isinstance(cell.value, str):
                    cell.data_type = "s"   # un texto que empieza con "=" no es una fórmula
                cell.alignment = Alignment(vertical="top", wrap_text=True)
                if o["asked"]:
                    cell.fill = PatternFill("solid", fgColor="D1D5DB")
    sheet.freeze_panes = "A3"
    sheet.auto_filter.ref = f"A2:H{max(sheet.max_row, 2)}"
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.print_title_rows = "1:2"
    path.parent.mkdir(parents=True, exist_ok=True)
    book.save(path)
