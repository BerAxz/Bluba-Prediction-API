from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
import math
import random

from app.models import Case, DailyFollowup, DysregulationEvent, ProfessionalSession, DataOrigin
from app.services.dysregulation_severity import SEVERITY_LABELS


PROFILES = [
    "Hipersensible Auditivo y Evitador Táctil",
    "Buscador Sensorial Vestibular y Propioceptivo",
    "Hipersensible Gustativo y Olfativo",
    "Hiporreactivo Propioceptivo y Visual",
]
TRAJECTORIES = ("STABLE", "PROGRESSIVE_LOAD", "RECOVERY", "SUDDEN_TRIGGER")
COVERAGE = {"COMPLETE": (0.95, 1.00), "MEDIUM": (0.70, 0.90), "SPARSE": (0.40, 0.70), "VERY_SPARSE": (0.10, 0.40)}
SLEEP_GOOD = ("Reparador", "Excelente")
SLEEP_BAD = ("Interrumpido", "Dificultad de Conciliación")
WAKE_GOOD = ("Tranquilo/Alegre",)
WAKE_BAD = ("Irritable/Llorando", "Cansado/Con Sueño")
REGULATION_GOOD = ("Excelente", "Estable con Apoyo")
REGULATION_BAD = ("Desregulación Frecuente", "Alto Riesgo de Desregulación")


@dataclass
class GeneratedCase:
    case: Case
    daily: list[DailyFollowup]
    sessions: list[ProfessionalSession]
    events: list[DysregulationEvent]
    trajectory: str
    coverage_profile: str


class SyntheticDataGenerator:
    """Deterministic, rule-based synthetic longitudinal data generator."""

    def __init__(self, seed: int):
        self.random = random.Random(seed)

    def _risk(self, trajectory: str, day: int, days: int, prior_events: int, trigger_day: int | None) -> float:
        progress = day / max(days - 1, 1)
        if trajectory == "PROGRESSIVE_LOAD": base = 0.12 + 0.62 * progress
        elif trajectory == "RECOVERY": base = 0.78 - 0.55 * progress
        elif trajectory == "SUDDEN_TRIGGER": base = 0.12 if trigger_day is None or day < trigger_day else 0.78 * math.exp(-max(day - trigger_day, 0) / 8)
        else: base = 0.24
        return max(0.01, min(0.99, base + min(prior_events * 0.04, 0.16) + self.random.uniform(-0.04, 0.04)))

    def _profile_trigger(self, profile: str):
        if "Auditivo" in profile: return ("Sobrecarga Sensorial", "ruido fuerte o sirena inesperada", "audífonos atenuadores", "Regulación Exitosa")
        if "Táctil" in profile: return ("Contacto Sensorial", "textura húmeda inesperada", "retirada gradual y presión profunda", "Regulación Parcial")
        if "Gustativo" in profile or "Olfativo" in profile: return ("Alimentación", "olor o alimento nuevo", "retirar estímulo y plato dividido", "Regulación Parcial")
        if "Vestibular" in profile: return ("Movimiento", "transición brusca de movimiento", "balanceo rítmico y pausa", "Regulación Exitosa")
        return ("Desregulación Emocional", "cambio visual inesperado", "apoyo visual y espacio tranquilo", "Regulación Exitosa")

    def _observable(self, value, coverage: float):
        return value if self.random.random() <= coverage else None

    def generate_case(self, number: int, days: int) -> GeneratedCase:
        case_id = f"SYN-{number:05d}"
        profile = self.random.choice(PROFILES)
        trajectory = self.random.choice(TRAJECTORIES)
        coverage_profile = self.random.choices(list(COVERAGE), weights=(35, 35, 20, 10), k=1)[0]
        coverage = self.random.uniform(*COVERAGE[coverage_profile])
        start = date(2026, 1, 1) + timedelta(days=self.random.randrange(90))
        trigger_day = self.random.randrange(max(1, days // 3), max(2, days * 2 // 3)) if trajectory == "SUDDEN_TRIGGER" else None
        case = Case(
            id_caso=case_id,
            rango_edad=self.random.choice(("3-4 años", "5-6 años", "7-8 años", "9-10 años")),
            diagnostico_principal="Trastorno del Espectro Autista (TEA)",
            perfil_sensorial_predominante=profile,
            data_origin=DataOrigin.SYNTHETIC,
            synthetic_trajectory=trajectory,
            synthetic_coverage_profile=coverage_profile,
        )
        daily, sessions, events = [], [], []
        prior_events = 0
        event_type, trigger, strategy, result = self._profile_trigger(profile)
        for day in range(days):
            current = start + timedelta(days=day)
            latent = self._risk(trajectory, day, days, prior_events, trigger_day)
            bad_sleep = self.random.random() < min(0.9, 0.18 + latent * 0.7)
            irritable = self.random.random() < min(0.9, 0.12 + latent * 0.75)
            high_alert = self.random.random() < min(0.9, 0.15 + latent * 0.7)
            daily.append(DailyFollowup(
                id_registro_diario=f"{case_id}-REG-{day + 1:03d}", id_caso=case_id, fecha=current,
                calidad_sueno=self._observable(self.random.choice(SLEEP_BAD if bad_sleep else SLEEP_GOOD), coverage),
                modo_despertar=self._observable(self.random.choice(WAKE_BAD if irritable else WAKE_GOOD), coverage),
                adherencia_medicacion=self._observable(self.random.choices(("Adherente", "Parcial", "No Aplica"), weights=(65, 20, 15))[0], coverage),
                estado_gastrointestinal=self._observable(self.random.choices(("Normal", "Estreñimiento", "Diarrea"), weights=(75, 15, 10))[0], coverage),
                nivel_regulacion_general_dia=self._observable(self.random.choice(REGULATION_BAD if high_alert else REGULATION_GOOD), coverage),
                latent_risk_probability=round(latent, 6),
            ))
            if day % 7 == 2 and self.random.random() <= coverage:
                initial = "Alto (Sobreexcitado)" if high_alert else "Óptimo (Regulado)"
                final = "Alto (Sobreexcitado)" if high_alert and self.random.random() < 0.55 else "Óptimo (Regulado)"
                sessions.append(ProfessionalSession(id_sesion=f"{case_id}-SES-{day + 1:03d}", id_caso=case_id, fecha_sesion=current, profesion=self.random.choice(("Terapeuta Ocupacional", "Fonoaudiólogo", "Psicopedagogo")), estado_asistencia="Presente", nivel_alerta_inicial=initial, actividades_realizadas="Actividad estructurada con apoyos visuales y sensoriales.", nivel_alerta_final=final, observaciones_profesional="Respuesta compatible con la trayectoria simulada."))
            event_probability = min(0.65, latent * 0.34)
            if self.random.random() < event_probability and self.random.random() <= coverage:
                prior_events += 1
                severity_level = 4 if latent > 0.88 else (3 if latent > 0.72 else (2 if latent > 0.42 else 1))
                intensity = SEVERITY_LABELS[severity_level]
                events.append(DysregulationEvent(id_evento=f"{case_id}-EVT-{len(events) + 1:03d}", id_caso=case_id, fecha_hora=datetime.combine(current, time(hour=self.random.randrange(8, 20), minute=self.random.choice((0, 15, 30, 45)))), tipo_evento=event_type, intensidad=intensity, severity_level=severity_level, detonante_gatillante=trigger, estrategia_calma_aplicada=strategy, resultado_estrategia="Regulación Parcial" if severity_level >= 3 else result))
        return GeneratedCase(case, daily, sessions, events, trajectory, coverage_profile)

    def generate(self, cases: int, days: int) -> list[GeneratedCase]:
        if cases < 1 or days < 1: raise ValueError("cases y days deben ser mayores que cero")
        return [self.generate_case(index, days) for index in range(1, cases + 1)]
