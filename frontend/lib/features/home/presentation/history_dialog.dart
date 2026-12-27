import 'package:flutter/material.dart';

import '../../../core/network/api_exception.dart';
import '../../../core/theme/app_text_styles.dart';
import '../../recognition/data/recognition_api.dart';
import '../../recognition/domain/recognition_history_item.dart';

class HistoryDialog extends StatefulWidget {
  const HistoryDialog({super.key, required this.api});

  final RecognitionApi api;

  @override
  State<HistoryDialog> createState() => _HistoryDialogState();
}

class _HistoryDialogState extends State<HistoryDialog> {
  late var _history = widget.api.fetchHistory();

  void _retry() {
    setState(() {
      _history = widget.api.fetchHistory();
    });
  }

  Widget _buildContent(
    BuildContext context,
    AsyncSnapshot<List<RecognitionHistoryItem>> snapshot,
  ) {
    if (snapshot.connectionState != ConnectionState.done) {
      return const Center(
        child: CircularProgressIndicator(semanticsLabel: 'Загрузка истории'),
      );
    }
    if (snapshot.hasError) {
      final error = snapshot.error;
      return Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(
            error is ApiException
                ? error.message
                : 'Не удалось загрузить историю.',
          ),
          const SizedBox(height: 16),
          OutlinedButton(onPressed: _retry, child: const Text('Повторить')),
        ],
      );
    }
    final items = snapshot.requireData;
    if (items.isEmpty) {
      return const Text('У вас пока нет результатов распознавания.');
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (var i = 0; i < items.length; i++) ...[
          if (i > 0) const Divider(height: 28),
          _HistoryEntry(item: items[i]),
        ],
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      insetPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 24),
      title: const Text('История распознаваний'),
      contentPadding: const EdgeInsets.fromLTRB(24, 16, 8, 8),
      content: SizedBox(
        width: 360,
        child: Scrollbar(
          thumbVisibility: true,
          child: SingleChildScrollView(
            primary: true,
            padding: const EdgeInsets.only(right: 16),
            child: FutureBuilder<List<RecognitionHistoryItem>>(
              future: _history,
              builder: _buildContent,
            ),
          ),
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: const Text('Закрыть'),
        ),
      ],
    );
  }
}

class _HistoryEntry extends StatelessWidget {
  const _HistoryEntry({required this.item});

  final RecognitionHistoryItem item;

  String _dateTime() {
    final date = item.createdAt.toLocal();
    String two(int n) => n.toString().padLeft(2, '0');
    return '${two(date.day)}.${two(date.month)}.${date.year} '
        '${two(date.hour)}:${two(date.minute)}:${two(date.second)}';
  }

  @override
  Widget build(BuildContext context) {
    final label = AppTextStyles.label.copyWith(
      color: Theme.of(context).colorScheme.onSurfaceVariant,
    );
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Wrap(
          alignment: WrapAlignment.spaceBetween,
          crossAxisAlignment: WrapCrossAlignment.center,
          spacing: 12,
          runSpacing: 4,
          children: [
            Text('№ ${item.number}', style: AppTextStyles.bodyBold),
            Text(_dateTime(), style: label),
          ],
        ),
        const SizedBox(height: 6),
        Text(
          item.text ?? 'Текст не распознан',
          style: item.text == null ? label : AppTextStyles.body,
        ),
      ],
    );
  }
}
