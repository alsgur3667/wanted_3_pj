import 'package:flutter/material.dart';

import '../../api/events.dart';
import '../theme.dart';

/// 도구 결과 표. 경로가 길어서 가로로 스크롤한다.
class ResultTable extends StatelessWidget {
  const ResultTable(this.table, {super.key});

  final TableData table;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    if (table.rows.isEmpty) {
      return Text('표시할 항목 없음', style: TextStyle(color: c.muted, fontSize: 13));
    }
    return SingleChildScrollView(
      scrollDirection: Axis.horizontal,
      child: DataTable(
        headingRowHeight: 32,
        dataRowMinHeight: 28,
        dataRowMaxHeight: 32,
        columnSpacing: 20,
        horizontalMargin: 8,
        headingTextStyle: TextStyle(color: c.muted, fontSize: 12, fontWeight: FontWeight.w600),
        dataTextStyle: TextStyle(color: c.text, fontSize: 12.5),
        columns: [for (final col in table.columns) DataColumn(label: Text(col))],
        rows: [
          for (final row in table.rows)
            DataRow(cells: [for (final cell in row) DataCell(SelectableText(cell))]),
        ],
      ),
    );
  }
}
