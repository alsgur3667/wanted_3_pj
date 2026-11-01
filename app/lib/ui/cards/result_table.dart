import 'package:flutter/material.dart';

import '../../api/events.dart';
import '../theme.dart';

/// 도구 결과 표. 열이 많고 경로가 길어서 가로로 스크롤한다. 스크롤 막대를 늘 보여 실수로 밀어도 되돌릴 수 있게 한다.
/// 여러 줄인 칸은 줄 높이가 늘어난다(10/30: 32px 에 갇혀 칸 안에서만 스크롤되던 것)
class ResultTable extends StatefulWidget {
  const ResultTable(this.table, {super.key});

  final TableData table;

  @override
  State<ResultTable> createState() => _ResultTableState();
}

class _ResultTableState extends State<ResultTable> {
  final scroll = ScrollController();

  @override
  void dispose() {
    scroll.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final table = widget.table;
    if (table.rows.isEmpty) {
      return Text('표시할 항목 없음', style: TextStyle(color: c.muted, fontSize: 13));
    }
    return Scrollbar(
      controller: scroll,
      thumbVisibility: true,
      child: SingleChildScrollView(
        controller: scroll,
        scrollDirection: Axis.horizontal,
        padding: const EdgeInsets.only(bottom: 10), // 스크롤 막대가 마지막 줄을 가리지 않게
        child: DataTable(
          headingRowHeight: 32,
          dataRowMinHeight: 28,
          dataRowMaxHeight: double.infinity,
          columnSpacing: 20,
          horizontalMargin: 8,
          headingTextStyle: TextStyle(color: c.muted, fontSize: 12, fontWeight: FontWeight.w600),
          dataTextStyle: TextStyle(color: c.text, fontSize: 12.5),
          columns: [for (final col in table.columns) DataColumn(label: Text(col))],
          rows: [
            for (final row in table.rows)
              DataRow(cells: [
                for (final cell in row)
                  DataCell(Padding(padding: const EdgeInsets.symmetric(vertical: 6), child: SelectableText(cell))),
              ]),
          ],
        ),
      ),
    );
  }
}
