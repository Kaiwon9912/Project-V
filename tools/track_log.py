"""M12: read and export the track log (``data/track-log.sqlite3``): everything the AI said.

    env\\Scripts\\python.exe tools\\track_log.py show                      # last 50 lines
    env\\Scripts\\python.exe tools\\track_log.py show --day 2026-11-20 --kind comment --search mèo
    env\\Scripts\\python.exe tools\\track_log.py show --viewer An --mode live --limit 200
    env\\Scripts\\python.exe tools\\track_log.py export --day 2026-11-20                # Excel
    env\\Scripts\\python.exe tools\\track_log.py export --format csv --since 2026-11-01 -o thang11.csv
    env\\Scripts\\python.exe tools\\track_log.py stats

Days and times are local. ``--since``/``--until`` take ``YYYY-MM-DD`` or ``YYYY-MM-DD HH:MM``
(``--until`` is exclusive). Excel files are written without extra packages.
"""
import argparse
import csv
from datetime import datetime, timedelta
from pathlib import Path
import sys
from xml.sax.saxutils import escape
import zipfile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from track_log import KINDS, LOG_PATH, MODES, TrackLog  # noqa: E402

KIND_NAMES = dict(reply='đáp chat riêng', proactive='tự hỏi (chat riêng)', reminder='nhắc việc',
                  comment='đáp bình luận', gift='cảm ơn quà', join='chào', thanks='cảm ơn', follow='cảm ơn follow',
                  share='cảm ơn chia sẻ', idle='tự nói', filler='câu chờ', game='trò chơi', read='đọc bình luận',
                  system='hệ thống')
MODE_NAMES = dict(chat='chat riêng', live='TikTok LIVE', simulation='giả lập')
COLUMNS = (('Thời gian', 20), ('Chế độ', 13), ('Loại', 18), ('Chi tiết', 12), ('Người xem', 22),
           ('Câu hỏi / bình luận', 60), ('AI nói', 80), ('Nghe hết', 9), ('Giây nói', 9), ('Lượt', 8))
PAGE = 5000


def moment(text):
    for pattern in ('%Y-%m-%d %H:%M', '%Y-%m-%d'):
        try:
            return int(datetime.strptime(text, pattern).timestamp() * 1000)
        except ValueError:
            pass
    raise argparse.ArgumentTypeError(f'Ngày giờ không hợp lệ: {text} (dùng YYYY-MM-DD hoặc "YYYY-MM-DD HH:MM")')


def local(ms):
    return datetime.fromtimestamp(ms / 1000).strftime('%Y-%m-%d %H:%M:%S')


def filters(args):
    since, until = args.since, args.until
    if args.day:
        start = moment(args.day)
        since, until = start, int((datetime.fromtimestamp(start / 1000) + timedelta(days=1)).timestamp() * 1000)
    return dict(since_ms=since, until_ms=until, mode=args.mode, kind=args.kind, viewer=args.viewer, text=args.search)


def rows(log, args, limit=None):
    """Matching rows, oldest first; ``limit`` keeps the newest ones."""
    if limit is not None:
        return log.query(**filters(args), limit=limit)[::-1]
    found, offset = [], 0
    while True:
        page = log.query(**filters(args), limit=PAGE, offset=offset, oldest_first=True)
        found.extend(page)
        if len(page) < PAGE:
            return found
        offset += PAGE


def values(row):
    return [local(row['at_ms']), MODE_NAMES.get(row['mode'], row['mode']), KIND_NAMES.get(row['kind'], row['kind']),
            row['detail'] or '', row['viewer'] or '', row['input'] or '', row['output'],
            'có' if row['done'] else 'bị ngắt', round((row['ms'] or 0) / 1000, 1), row['turn']]


def column_name(index):
    name = ''
    index += 1
    while index:
        index, rest = divmod(index - 1, 26)
        name = chr(65 + rest) + name
    return name


def cell(ref, value, style=0):
    styled = f' s="{style}"' if style else ''
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f'<c r="{ref}"{styled}><v>{value}</v></c>'
    text = escape(''.join(ch for ch in str(value) if ch in '\t\n\r' or ord(ch) >= 32))
    return f'<c r="{ref}" t="inlineStr"{styled}><is><t xml:space="preserve">{text}</t></is></c>'


def write_xlsx(path, table):
    """A minimal Excel workbook: one sheet, bold frozen header, column widths, wrapped text."""
    header = [name for name, _ in COLUMNS]
    sheet = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
             '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">',
             '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" '
             'state="frozen"/></sheetView></sheetViews>', '<cols>']
    sheet += [f'<col min="{i}" max="{i}" width="{width}" customWidth="1"/>' for i, (_, width) in enumerate(COLUMNS, 1)]
    sheet.append('</cols><sheetData>')
    for number, line in enumerate([header] + table, 1):
        style = 1 if number == 1 else 2
        sheet.append(f'<row r="{number}">' + ''.join(cell(f'{column_name(i)}{number}', value, style)
                                                      for i, value in enumerate(line)) + '</row>')
    last = f'{column_name(len(COLUMNS) - 1)}{max(1, len(table) + 1)}'
    sheet.append(f'</sheetData><autoFilter ref="A1:{last}"/></worksheet>')
    styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
              '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
              '<font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
              '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
              '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
              '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
              '<cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
              '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
              '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1">'
              '<alignment vertical="top" wrapText="1"/></xf></cellXfs></styleSheet>')
    files = {
        '[Content_Types].xml': '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            '</Types>',
        '_rels/.rels': '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            '</Relationships>',
        'xl/workbook.xml': '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="Track log" sheetId="1" r:id="rId1"/></sheets>'
            '<definedNames><definedName name="_xlnm._FilterDatabase" localSheetId="0" hidden="1">'
            f"'Track log'!$A$1:${column_name(len(COLUMNS) - 1)}${max(1, len(table) + 1)}</definedName></definedNames>"
            '</workbook>',
        'xl/_rels/workbook.xml.rels': '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
            '</Relationships>',
        'xl/styles.xml': styles,
        'xl/worksheets/sheet1.xml': ''.join(sheet),
    }
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, text in files.items():
            archive.writestr(name, text)


def write_csv(path, table):
    with open(path, 'w', encoding='utf-8-sig', newline='') as output:  # the BOM lets Excel read the accents
        writer = csv.writer(output)
        writer.writerow([name for name, _ in COLUMNS])
        writer.writerows(table)


def show(log, args):
    found = rows(log, args, limit=args.limit)
    if not found:
        print('Không có dòng nào khớp.')
        return
    for row in found:
        who = f" · {row['viewer']}" if row['viewer'] else ''
        kind = KIND_NAMES.get(row['kind'], row['kind']) + (f" ({row['detail']})" if row['detail'] else '')
        print(f"{local(row['at_ms'])} · {MODE_NAMES.get(row['mode'], row['mode'])} · {kind}{who}")
        if row['input']:
            print(f"   hỏi: {row['input']}")
        print(f"   AI : {row['output']}" + ('' if row['done'] else '  [bị ngắt]'))


def export(log, args):
    table = [values(row) for row in rows(log, args)]
    output = Path(args.output or ROOT / 'data' / 'exports' /
                  f"track-log-{args.day or datetime.now().strftime('%Y-%m-%d_%H%M')}.{args.format}")
    output.parent.mkdir(parents=True, exist_ok=True)
    (write_xlsx if args.format == 'xlsx' else write_csv)(output, table)
    print(f'Đã xuất {len(table)} dòng: {output}')
    return output


def stats(log, args):
    data = log.stats()
    if not data['lines']:
        print('Track log đang trống.')
        return
    print(f"{data['lines']} dòng · từ {local(data['first_ms'])} đến {local(data['last_ms'])} · "
          f"{data['bytes'] / 1024 / 1024:.2f} MB")
    for item in data['kinds']:
        print(f"  {MODE_NAMES.get(item['mode'], item['mode']):12} {KIND_NAMES.get(item['kind'], item['kind']):20} {item['lines']}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--db', default=str(LOG_PATH), help='tệp track log (mặc định data/track-log.sqlite3)')
    commands = parser.add_subparsers(dest='command', required=True)
    for name, help_text in (('show', 'in các dòng gần nhất'), ('export', 'xuất Excel hoặc CSV'), ('stats', 'thống kê')):
        command = commands.add_parser(name, help=help_text)
        if name == 'stats':
            continue
        command.add_argument('--day', help='một ngày, YYYY-MM-DD (giờ máy)')
        command.add_argument('--since', type=moment, help='từ lúc, YYYY-MM-DD hoặc "YYYY-MM-DD HH:MM"')
        command.add_argument('--until', type=moment, help='đến trước lúc, cùng dạng')
        command.add_argument('--kind', action='append', choices=KINDS, help='loại dòng, lặp lại được')
        command.add_argument('--mode', action='append', choices=MODES, help='chat, live hoặc simulation')
        command.add_argument('--viewer', help='một phần tên người xem')
        command.add_argument('--search', help='chữ có trong câu hỏi hoặc lời AI')
        if name == 'show':
            command.add_argument('--limit', type=int, default=50, help='số dòng (mặc định 50)')
        else:
            command.add_argument('--format', choices=('xlsx', 'csv'), default='xlsx')
            command.add_argument('-o', '--output', help='tệp ra (mặc định data/exports/track-log-<ngày>.<đuôi>)')
    args = parser.parse_args(argv)
    if args.command != 'stats' and args.day:
        try:
            moment(args.day)  # report a bad day before opening anything
        except argparse.ArgumentTypeError as error:
            parser.error(str(error))
    path = Path(args.db)
    if not path.is_file():
        print('Chưa có track log. Track log bắt đầu ghi khi app được mở lại sau bản cập nhật này.')
        return None
    log = TrackLog(path)
    try:
        return dict(show=show, export=export, stats=stats)[args.command](log, args)
    finally:
        log.close()


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    main()
