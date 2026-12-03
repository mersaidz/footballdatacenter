"""
Russian names for metrics. The catalogue keeps OpenField's English names (what the
provider sends and what the club recognises in OpenField); the API swaps them for these
when the user reads in Russian. Short labels are column headers: 12 characters at most.
Abbreviations S&C staff use in every language (HSR, PL, Vmax, MDL, HMLD, RHIE, EDI) stay.
"""
from django.utils.translation import get_language

RU: dict[str, tuple[str, str]] = {
    # key: (label, short_label)
    'duration': ('Время', 'Мин'),
    'total_distance': ('Дистанция', 'Дист.'),
    'hsr_distance': ('Скоростной бег (HSR)', 'HSR'),
    'sprint_distance': ('Спринт', 'Спринт'),
    'max_speed': ('Максимальная скорость', 'Vmax'),
    'accelerations': ('Ускорения', 'Ускор.'),
    'decelerations': ('Торможения', 'Торм.'),
    'player_load': ('PlayerLoad', 'PL'),
    'total_acceleration_load': ('Нагрузка ускорений', 'Нагр. ускор.'),
    'explosive_efforts': ('Взрывные усилия', 'Взрывн.'),
    # heart rate
    'mean_heart_rate': ('Средний пульс', 'Пульс ср.'),
    'max_heart_rate': ('Максимальный пульс', 'Пульс макс.'),
    'percentage_avg_heart_rate': ('Средний пульс, % от макс.', 'Пульс ср. %'),
    'percentage_max_heart_rate': ('Пиковый пульс, % от макс.', 'Пульс макс. %'),
    'heart_rate_exertion': ('Пульсовая нагрузка (HR Exertion)', 'HR Exertion'),
    'heart_rate_band6_total_duration': ('Время в пульсовой зоне 6', 'Пульс з6'),
    'heart_rate_band7_total_duration': ('Время в пульсовой зоне 7', 'Пульс з7'),
    'heart_rate_band8_total_duration': ('Время в пульсовой зоне 8', 'Пульс з8'),
    # mechanical / multidirectional
    'total_mechanical_work': ('Механическая работа', 'Мех. работа'),
    'mechanical_work_per_minute': ('Механическая работа в минуту', 'Мех./мин'),
    'max_mechanical_power': ('Макс. механическая мощность', 'Макс. мех.'),
    'average_mechanical_power': ('Средняя механическая мощность', 'Ср. мех.'),
    'total_multidirectional_load': ('Разнонаправленная нагрузка (MDL)', 'MDL'),
    'lateral_load': ('Боковая нагрузка', 'Бок.'),
    'lateral_load_left': ('Боковая нагрузка влево', 'Бок. Л'),
    'lateral_load_right': ('Боковая нагрузка вправо', 'Бок. П'),
    'high_lateral_load_left': ('Высокая боковая нагрузка влево', 'Выс. бок. Л'),
    'high_lateral_load_right': ('Высокая боковая нагрузка вправо', 'Выс. бок. П'),
    'max_multidirectional_acceleration': ('Макс. ускорение (все направления)', 'Макс. уск.'),
    'max_multidirectional_deceleration': ('Макс. торможение (все направления)', 'Макс. торм.'),
    # metabolic
    'average_metabolic_power': ('Средняя метаболическая мощность', 'Метаб. мощн.'),
    'equivalent_distance': ('Эквивалентная дистанция', 'Экв. дист.'),
    'equivalent_distance_index': ('Индекс эквивалентной дистанции (EDI)', 'EDI'),
    'high_metabolic_load_distance': ('Дистанция высокой метаболической нагрузки (HMLD)', 'HMLD'),
    'high_metabolic_power_efforts': ('Усилия высокой метаболической мощности', 'Усил. HMP'),
    # repeated high-intensity efforts
    'rhie_bout_count': ('Серии повторных рывков (RHIE)', 'Серии RHIE'),
    'rhie_average_effort_count': ('Рывков в серии, в среднем', 'Рывк./серия'),
    'rhie_max_effort_count': ('Рывков в серии, максимум', 'Макс. рывк.'),
    'rhie_average_effort_duration': ('Длительность рывка, в среднем', 'Длит. рывка'),
    'rhie_average_effort_recovery': ('Отдых между рывками, в среднем', 'Отдых рывк.'),
    'rhie_average_bout_recovery': ('Отдых между сериями, в среднем', 'Отдых серий'),
    # goalkeepers
    'total_goalkeeping_dives': ('Нырки', 'Нырки'),
    'total_dive_load': ('Нагрузка нырков', 'Нагр. нырк.'),
    'total_dive_load_high_intensity': ('Нагрузка нырков (высокая интенсивность)', 'Интенс. нырк.'),
    'total_dives_left': ('Нырки влево', 'Нырки Л'),
    'total_dives_right': ('Нырки вправо', 'Нырки П'),
    'total_jumps': ('Прыжки', 'Прыжки'),
}

UNITS_RU = {'m': 'м', 'km/h': 'км/ч', 'min': 'мин', 's': 'с', 'AU': 'у.е.', 'W/kg': 'Вт/кг', 'm/s²': 'м/с²',
            'n': '', 'ratio': '', '%': '%'}


def _ru() -> bool:
    return (get_language() or 'ru').startswith('ru')


def localize(key: str, label: str, short_label: str, unit: str) -> tuple[str, str, str]:
    """(label, short_label, unit) in the reader's language; unknown metrics keep the provider's names."""
    if not _ru():
        return str(label), short_label or str(label), unit
    ru = RU.get(key.replace('-', '_'))
    if ru is None:
        return str(label), short_label or str(label), UNITS_RU.get(unit, unit)
    return ru[0], ru[1], UNITS_RU.get(unit, unit)


def metric_dict(d, **extra) -> dict:
    """A MetricDefinition as the screens and reports want it."""
    label, short, unit = localize(d.key, d.label, d.short_label, d.unit)
    return {'key': d.key, 'label': label, 'short_label': short, 'unit': unit, 'category': d.category, **extra}
