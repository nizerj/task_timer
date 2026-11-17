"""Writing the task sheet (and the graph data tab) as a formatted
OpenDocument Spreadsheet (export only).

The workbook has the "Tasks" sheet and, when given, more sheets (e.g. "Graph
Data"); a sheet can hold several tables separated by a blank row.

The cells carry real types, so the file behaves like a hand-made spreadsheet:
- dates are date cells shown as YYYY-MM-DD (sortable, filterable);
- times are duration cells shown as [HH]:MM:SS, so they can be summed and
  totals over 24 hours display correctly (e.g. 27:00:00);
- the task code is always a text cell, so codes like "00417" keep their zeros;
- money and hours are numbers with two decimals; Start/End are clock times;
- columns are sized to their content, the header row is styled and frozen,
  ended tasks are greyed out, and printing fits all columns on one page width.

The cell text is the same as in the CSV file.
"""

import re
from typing import Dict, List, Optional, Sequence, Tuple

import odf.opendocument
from odf.config import ConfigItem, ConfigItemMapEntry, ConfigItemMapIndexed, ConfigItemMapNamed, ConfigItemSet
from odf.number import DateStyle, Day, Hours, Minutes, Month, Number, NumberStyle, Seconds, Text, TimeStyle, Year
from odf.style import (
    MasterPage,
    PageLayout,
    PageLayoutProperties,
    ParagraphProperties,
    Style,
    TableCellProperties,
    TableColumnProperties,
    TableProperties,
    TableRowProperties,
    TextProperties,
)
from odf.table import Table, TableCell, TableColumn, TableRow
from odf.text import P

from .layout import COL_CODE, COL_ENDED, COL_NAME, COL_STARTED, COL_STATUS, COL_TOTAL, SESSION_PREFIX, STATUS_ENDED

SHEET_NAME = "Tasks"
HEADER_BACKGROUND = "#1e293b"
HEADER_COLOR = "#f8fafc"
ENDED_COLOR = "#808080"
ACTIVE_COLOR = "#047857"

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DURATION_RE = re.compile(r"^(\d+):([0-5]\d):([0-5]\d)$")

# Cell kinds by column header (task sheet and graph data tables)
_KIND_BY_HEADER = {
    COL_NAME: "text",
    COL_CODE: "code",
    COL_STARTED: "date",
    COL_ENDED: "date",
    COL_TOTAL: "duration",
    COL_STATUS: "status",
    "Task Started": "date",
    "Date": "date",
    "Start": "clock",
    "End": "clock",
    "Duration": "duration",
    "Flat Rate (1st hour)": "money",
    "Hour Rate": "money",
    "Expected Payment": "money",
    "Payment": "money",
    "Limit (hours)": "number",
    "Total Time (decimal)": "number",
    "Hours Worked": "number",
    "Payable Hours": "number",
    "Hours": "number",
    "Note": "text",
}
_ALIGN = {"text": "start", "code": "start", "date": "center", "duration": "end", "status": "center",
          "clock": "center", "money": "end", "number": "end"}
_MIN_WIDTH_CM = {"text": 4.0, "code": 2.4, "date": 2.8, "duration": 2.6, "status": 2.2,
                 "clock": 2.0, "money": 2.4, "number": 2.2}
_DATA_STYLE = {"date": "N_ISODate", "duration": "N_Duration", "clock": "N_Duration",
               "money": "N_Money", "number": "N_Number"}

Block = Tuple[Sequence[str], Sequence[Sequence[str]]]   # (headers, rows)
SheetSpec = Tuple[str, List[Block]]                      # (sheet name, tables)


def column_kind(header: str) -> str:
    if header.startswith(SESSION_PREFIX):
        return "duration"
    return _KIND_BY_HEADER.get(header, "text")


def duration_value(text: str) -> Optional[str]:
    """'27:05:09' -> ODF duration 'PT27H05M09S' (None if not HH:MM:SS)."""
    m = _DURATION_RE.match(text.strip())
    if not m:
        return None
    return f"PT{int(m.group(1)):02d}H{m.group(2)}M{m.group(3)}S"


def _column_width_cm(kind: str, header: str, values: List[str]) -> float:
    longest = max([len(header)] + [len(v) for v in values])
    # ~0.21 cm per character at 10pt, plus padding; headers are bold (+10%).
    width = max(len(header) * 0.24, longest * 0.21) + 0.5
    return round(min(max(width, _MIN_WIDTH_CM[kind]), 12.0), 2)


class _Styles:
    """Creates (once) and returns the automatic styles used by the cells."""

    def __init__(self, doc):
        self.doc = doc
        self._cells: Dict[str, Style] = {}

        date_style = DateStyle(name="N_ISODate")
        date_style.addElement(Year(style="long"))
        date_style.addElement(Text(text="-"))
        date_style.addElement(Month(style="long"))
        date_style.addElement(Text(text="-"))
        date_style.addElement(Day(style="long"))
        doc.automaticstyles.addElement(date_style)

        # truncate-on-overflow=false shows 27:00:00 instead of wrapping at 24h
        duration_style = TimeStyle(name="N_Duration", truncateonoverflow="false")
        duration_style.addElement(Hours(style="long"))
        duration_style.addElement(Text(text=":"))
        duration_style.addElement(Minutes(style="long"))
        duration_style.addElement(Text(text=":"))
        duration_style.addElement(Seconds(style="long"))
        doc.automaticstyles.addElement(duration_style)

        for name, grouping in (("N_Money", "true"), ("N_Number", "false")):
            number_style = NumberStyle(name=name)
            number_style.addElement(Number(decimalplaces="2", minintegerdigits="1", grouping=grouping))
            doc.automaticstyles.addElement(number_style)

        self.header_row = Style(name="ro_header", family="table-row")
        self.header_row.addElement(TableRowProperties(rowheight="0.75cm", useoptimalrowheight="false"))
        doc.automaticstyles.addElement(self.header_row)

    def cell(self, kind: str, header: bool = False, ended: bool = False, status: str = "") -> Style:
        key = f"{kind}|{header}|{ended}|{status}"
        if key in self._cells:
            return self._cells[key]
        data_style = None if header else _DATA_STYLE.get(kind)
        extra = {"datastylename": data_style} if data_style else {}
        style = Style(name=f"ce{len(self._cells) + 1}", family="table-cell", **extra)
        cell_props = {"verticalalign": "middle", "padding": "0.06cm"}
        text_props = {}
        if header:
            cell_props.update(backgroundcolor=HEADER_BACKGROUND, borderbottom="0.06pt solid #000000")
            text_props.update(color=HEADER_COLOR, fontweight="bold")
        elif ended:
            text_props.update(color=ENDED_COLOR)
        if kind == "status" and not header:
            text_props.update(fontweight="bold", color=ENDED_COLOR if status == STATUS_ENDED else ACTIVE_COLOR)
        style.addElement(TableCellProperties(**cell_props))
        style.addElement(ParagraphProperties(textalign="center" if header else _ALIGN[kind]))
        if text_props:
            style.addElement(TextProperties(**text_props))
        self.doc.automaticstyles.addElement(style)
        self._cells[key] = style
        return style

    def column(self, index: int, width_cm: float) -> Style:
        name = f"co_{str(width_cm).replace('.', '_')}"
        if name in self._cells:
            return self._cells[name]
        style = Style(name=name, family="table-column")
        self._cells[name] = style
        style.addElement(TableColumnProperties(columnwidth=f"{width_cm}cm", breakbefore="auto"))
        self.doc.automaticstyles.addElement(style)
        return style


def _make_cell(kind: str, value: str, style: Style) -> TableCell:
    text = str(value)
    if kind == "date" and _DATE_RE.match(text):
        cell = TableCell(valuetype="date", datevalue=text, stylename=style)
    elif kind in ("duration", "clock") and duration_value(text):
        cell = TableCell(valuetype="time", timevalue=duration_value(text), stylename=style)
    elif kind in ("money", "number") and _is_number(text):
        cell = TableCell(valuetype="float", value=text, stylename=style)
    elif text:
        cell = TableCell(valuetype="string", stylename=style)
    else:
        return TableCell(stylename=style)
    cell.addElement(P(text=text))
    return cell


def _is_number(text: str) -> bool:
    try:
        float(text)
        return True
    except ValueError:
        return False


def _add_page_setup(doc) -> Style:
    """Landscape A4, all columns scaled onto one page width when printing."""
    layout = PageLayout(name="pm1")
    layout.addElement(PageLayoutProperties(
        printorientation="landscape", pagewidth="29.7cm", pageheight="21cm",
        margintop="1cm", marginbottom="1cm", marginleft="1cm", marginright="1cm",
        scaletox="1", scaletoy="0",
    ))
    doc.automaticstyles.addElement(layout)
    doc.masterstyles.addElement(MasterPage(name="Default", pagelayoutname=layout))
    table_style = Style(name="ta1", family="table", masterpagename="Default")
    table_style.addElement(TableProperties(display="true"))
    doc.automaticstyles.addElement(table_style)
    return table_style


def _freeze_header_row(doc) -> None:
    """View settings that keep the header row visible while scrolling."""
    def item(name, kind, value):
        ci = ConfigItem(name=name, type=kind)
        ci.addText(str(value))
        return ci

    view_settings = ConfigItemSet(name="ooo:view-settings")
    views = ConfigItemMapIndexed(name="Views")
    view = ConfigItemMapEntry()
    view.addElement(item("ViewId", "string", "view1"))
    tables = ConfigItemMapNamed(name="Tables")
    sheet = ConfigItemMapEntry(name=SHEET_NAME)
    for name, kind, value in [
        ("HorizontalSplitMode", "short", 0), ("VerticalSplitMode", "short", 2),
        ("HorizontalSplitPosition", "int", 0), ("VerticalSplitPosition", "int", 1),
        ("ActiveSplitRange", "short", 2), ("PositionLeft", "int", 0), ("PositionRight", "int", 0),
        ("PositionTop", "int", 0), ("PositionBottom", "int", 1),
    ]:
        sheet.addElement(item(name, kind, value))
    tables.addElement(sheet)
    view.addElement(tables)
    view.addElement(item("ActiveTable", "string", SHEET_NAME))
    views.addElement(view)
    view_settings.addElement(views)
    doc.settings.addElement(view_settings)


def _write_table(doc, styles: _Styles, table_style: Style, name: str, blocks: List[Block]) -> Table:
    table = Table(name=name, stylename=table_style)

    # Column widths fit the widest content of that column in any block.
    widths: Dict[int, float] = {}
    for headers, rows in blocks:
        for i, header in enumerate(headers):
            kind = column_kind(header)
            values = [str(r[i]) for r in rows if i < len(r)]
            widths[i] = max(widths.get(i, 0.0), _column_width_cm(kind, header, values))
    for i in range(len(widths)):
        table.addElement(TableColumn(stylename=styles.column(i, widths[i])))

    for number, (headers, rows) in enumerate(blocks):
        if number:
            table.addElement(TableRow())  # blank row between tables
        kinds = [column_kind(h) for h in headers]
        header_row = TableRow(stylename=styles.header_row)
        for header, kind in zip(headers, kinds):
            cell = TableCell(valuetype="string", stylename=styles.cell(kind, header=True))
            cell.addElement(P(text=header))
            header_row.addElement(cell)
        table.addElement(header_row)

        status_index = list(headers).index(COL_STATUS) if COL_STATUS in headers else None
        for row_data in rows:
            table_row = TableRow()
            status = row_data[status_index] if status_index is not None and status_index < len(row_data) else ""
            ended = status == STATUS_ENDED
            for i, val in enumerate(row_data):
                kind = kinds[i] if i < len(kinds) else "text"
                table_row.addElement(_make_cell(kind, str(val), styles.cell(kind, ended=ended, status=status)))
            table.addElement(table_row)
    return table


def write_workbook(path: str, sheets: Sequence[SheetSpec]) -> None:
    """Write several sheets; the first one gets a frozen header row."""
    doc = odf.opendocument.OpenDocumentSpreadsheet()
    styles = _Styles(doc)
    table_style = _add_page_setup(doc)
    for name, blocks in sheets:
        doc.spreadsheet.addElement(_write_table(doc, styles, table_style, name, list(blocks)))
    _freeze_header_row(doc)
    doc.save(path)


def write_ods(path: str, headers: Sequence[str], rows: Sequence[Sequence[str]],
              extra_sheets: Sequence[SheetSpec] = ()) -> None:
    """The task sheet (plus optional extra sheets)."""
    write_workbook(path, [(SHEET_NAME, [(headers, rows)])] + list(extra_sheets))
