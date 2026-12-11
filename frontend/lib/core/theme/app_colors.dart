import 'package:material_ui/material_ui.dart';

/// Фирменные цвета Росатом (из Emotions, colors.json).
class AppColors {
  AppColors._();

  // Основные
  static const primary = Color(0xFF003274);
  static const primaryHover = Color(0xFF134587);
  static const primaryActive = Color(0xFF265189);

  // Фоны
  static const background = Color(0xFFECF0F1);
  static const surface = Color(0xFFFFFFFF);

  // Текст
  static const textPrimary = Color(0xFF24364B);
  static const textSecondary = Color(0xFF758398);
  static const textOnPrimary = Color(0xFFFFFFFF);

  // Границы
  static const borderCard = Color(0xFFDBE2EF);
  static const borderField = Color(0xFFCBD6E4);

  // Акценты
  static const focus = Color(0xFF2E85CC);
  static const icon = Color(0xFF6281A8);

  // Семантика
  static const success = Color(0xFF2D7550);
  static const successBg = Color(0xFFEBF6EF);
  static const error = Color(0xFF9F3433);
  static const errorBg = Color(0xFFFFF1F0);
  static const warning = Color(0xFF827045);
  static const warningBg = Color(0xFFF4EFE1);

  // Нейтральные
  static const divider = Color(0xFFDBE2EF);
  static const disabled = Color(0xFFCBD6E4);
}
