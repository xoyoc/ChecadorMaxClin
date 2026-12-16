# Task 5 Report: Night/Double Shifts & Weekly Overtime (2027 Rules)

## Summary of Changes
1. **`RegistroAsistencia` Model (`registros/models.py`)**:
   - Added `fecha_jornada` DateField with database indexing to properly group night shifts crossing midnight (e.g., entry 22:00, exit 06:00 next day).
   - Removed `unique_together = ['empleado', 'fecha']` to allow multiple shifts per day without overlapping.
   - Added overlap validation in `clean()` and midnight-crossing calculation logic in `calcular_horas_trabajadas`.
   - Implemented `verificar_autocierre()` method to automatically flag unclosed shifts exceeding 16 hours as "salida faltante" (`dudoso=True`).
   - Added database migration `0006_alter_registroasistencia_options_and_more`.

2. **Reportes Service (`registros/services/reportes.py`)**:
   - Updated statistical and summary queries to filter and group by `fecha_jornada`.
   - Implemented `calcular_horas_extra_semana()` applying 2027 Mexican labor law rules (46 hours regular max, up to 9 hours double overtime, and any excess as triple overtime).

3. **Unit Tests (`registros/tests_shifts.py`)**:
   - Covered night shift attendance and `fecha_jornada` grouping.
   - Covered 16-hour auto-close for unclosed shifts.
   - Covered 2027 weekly overtime calculation rules (regular, double, and triple hours).

## Test Results
- Ran `python manage.py test`: All 30 unit tests passed successfully.

## Git Commit
- Committed locally with message: `"feat: add support for night/double shifts, 16h auto-close and 2027 weekly overtime calculation"`. (No push to remote).
