// Карточка поля: текст, класс, область и удаление.
import 'package:material_ui/material_ui.dart';

class FieldCard extends StatelessWidget {
  final int index;
  final String className;
  final TextEditingController textController;
  final bool isSaving;
  final VoidCallback onClassTap;
  final VoidCallback onAreaTap;
  final VoidCallback onDeleteTap;

  const FieldCard({
    super.key,
    required this.index,
    required this.className,
    required this.textController,
    required this.isSaving,
    required this.onClassTap,
    required this.onAreaTap,
    required this.onDeleteTap,
  });

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 6),
      child: Container(
        decoration: BoxDecoration(
          border: Border.all(color: Colors.grey.shade400),
          borderRadius: BorderRadius.circular(2),
        ),
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Row(
                  children: [
                    Text(
                      (index + 1).toString().padLeft(2, '0'),
                      style: const TextStyle(
                        fontSize: 12,
                        color: Colors.black54,
                      ),
                    ),
                    const SizedBox(width: 8),
                    InkWell(
                      onTap: isSaving ? null : onClassTap,
                      child: Row(
                        children: [
                          Text(
                            className,
                            style: const TextStyle(
                              fontWeight: FontWeight.w500,
                              decoration: TextDecoration.underline,
                              fontSize: 13,
                            ),
                          ),
                          const Icon(Icons.arrow_drop_down, size: 16),
                        ],
                      ),
                    ),
                  ],
                ),
                Row(
                  children: [
                    InkWell(
                      onTap: isSaving ? null : onAreaTap,
                      child: const Text(
                        'Область',
                        style: TextStyle(
                          decoration: TextDecoration.underline,
                          fontSize: 13,
                          color: Colors.black87,
                        ),
                      ),
                    ),
                    const SizedBox(width: 16),
                    InkWell(
                      onTap: isSaving ? null : onDeleteTap,
                      child: const Icon(
                        Icons.close,
                        size: 18,
                        color: Colors.black54,
                      ),
                    ),
                  ],
                ),
              ],
            ),
            const SizedBox(height: 8),
            TextField(
              controller: textController,
              enabled: !isSaving,
              maxLength: 4096,
              autocorrect: false,
              enableSuggestions: false,
              style: const TextStyle(fontSize: 14),
              decoration: const InputDecoration(
                isDense: true,
                contentPadding: EdgeInsets.symmetric(
                  horizontal: 12,
                  vertical: 12,
                ),
                border: OutlineInputBorder(),
                enabledBorder: OutlineInputBorder(
                  borderSide: BorderSide(color: Colors.black26),
                ),
                focusedBorder: OutlineInputBorder(
                  borderSide: BorderSide(color: Colors.black87),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
