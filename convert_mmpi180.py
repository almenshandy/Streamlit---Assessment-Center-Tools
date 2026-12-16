from copy import copy
from io import BytesIO
from pathlib import Path
import re
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
import streamlit as st


def convert_workbook(content: bytes) -> tuple[bytes, int, int, int]:
    workbook = load_workbook(BytesIO(content))
    targets = [sheet for sheet in workbook.worksheets if sheet.title.lower().startswith("mmpi_567")]
    if "R001" not in workbook.sheetnames or len(targets) != 1:
        raise ValueError("Workbook harus memiliki sheet R001 dan satu sheet berawalan mmpi_567.")

    source = workbook["R001"]
    target = targets[0]
    expected_headers = ("id", "peserta", "nomor", "jawaban")
    if tuple(str(target.cell(1, i).value).strip().lower() for i in range(1, 5)) != expected_headers:
        raise ValueError("Kolom A–D pada sheet mmpi_567 harus berjudul id, peserta, nomor, dan jawaban.")
    if str(source["A1"].value).strip().upper() != "NO":
        raise ValueError("Kolom A pada sheet R001 harus berjudul NO.")

    columns = {}
    for cell in source[1][2:]:
        match = re.fullmatch(r"S(\d+)", str(cell.value).strip(), re.IGNORECASE)
        if match:
            number = int(match[1])
            if number in columns:
                raise ValueError(f"Judul butir S{number} muncul lebih dari sekali di R001.")
            columns[number] = cell.column
    if set(columns) != set(range(1, 184)):
        raise ValueError("Sheet R001 harus memuat butir S1 sampai S183.")

    records = []
    participants = set()
    blank_count = 0
    for row in source.iter_rows(min_row=2):
        participant = row[0]
        answers = [row[columns[number] - 1] for number in range(1, 184)]
        if participant.value in (None, ""):
            if any(cell.value not in (None, "") for cell in row[1:]):
                raise ValueError(f"Nomor peserta kosong di R001!{participant.coordinate}.")
            continue
        code = participant.value
        if participant.data_type == "n" and isinstance(code, int):
            width = len(participant.number_format)
            code = str(code).zfill(width) if re.fullmatch(r"0+", participant.number_format) else str(code)
        if not isinstance(code, str) or not code.strip() or participant.data_type not in ("s", "n"):
            raise ValueError(f"Nomor peserta tidak valid di R001!{participant.coordinate}.")
        if code in participants:
            raise ValueError(f"Nomor peserta duplikat di R001!{participant.coordinate}.")
        participants.add(code)
        for number, cell in enumerate(answers, start=1):
            answer = cell.value
            if answer in (None, ""):
                answer = None
                blank_count += 1
            elif isinstance(answer, bool) or answer not in (1, 2, "1", "2"):
                raise ValueError(f"Jawaban di R001!{cell.coordinate} harus 1, 2, atau kosong.")
            records.append((len(records) + 1, code, number, answer))
    if not records:
        raise ValueError("Sheet R001 belum berisi data peserta.")

    template = target[2][:4]
    for row_index in range(2, max(target.max_row, len(records) + 1) + 1):
        record = records[row_index - 2] if row_index <= len(records) + 1 else (None,) * 4
        for col_index, value in enumerate(record, start=1):
            cell = target.cell(row_index, col_index)
            if not cell.has_style:
                base = template[col_index - 1]
                cell.font = copy(base.font)
                cell.fill = copy(base.fill)
                cell.border = copy(base.border)
                cell.alignment = copy(base.alignment)
                cell.number_format = base.number_format
            cell.value = value
            if value is not None and (col_index == 2 or isinstance(value, str)):
                cell.data_type = "s"
    target.auto_filter.ref = f"A1:D{len(records) + 1}"
    output = BytesIO()
    workbook.save(output)
    return output.getvalue(), len(participants), len(records), blank_count


def render_converter() -> None:
    st.title("Konversi Excel MMPI")
    uploaded = st.file_uploader("Unggah workbook Excel", type=["xlsx"])
    if uploaded is None:
        return

    try:
        result, participants, rows, blanks = convert_workbook(uploaded.getvalue())
    except (BadZipFile, InvalidFileException, ParseError, KeyError):
        st.error("Workbook tidak dapat dibaca. Pilih file Excel .xlsx yang valid.")
        return
    except ValueError as error:
        st.error(str(error))
        return

    st.success(f"{participants} peserta · {rows} baris hasil · {blanks} jawaban kosong")
    st.download_button(
        "Unduh Excel hasil konversi",
        result,
        file_name=f"{Path(uploaded.name).stem} - Konversi R001.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


def main() -> None:
    st.set_page_config(page_title="Konversi Excel MMPI")
    render_converter()


if __name__ == "__main__":
    main()
