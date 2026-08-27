from datetime import datetime, time
from app.models import Case
from app.services.timeline_service import TimelineService

def case_timeline(case: Case):
    items = []
    for x in case.daily_followups:
        items.append({"timestamp": datetime.combine(x.fecha, time.min), "type": "daily_followup", "id": x.id_registro_diario, "data": {"quality_sleep": x.calidad_sueno, "regulation_level": x.nivel_regulacion_general_dia}})
    for x in case.sessions:
        items.append({"timestamp": datetime.combine(x.fecha_sesion, time.min), "type": "professional_session", "id": x.id_sesion, "data": {"profession": x.profesion, "attendance": x.estado_asistencia, "alert_initial": x.nivel_alerta_inicial, "alert_final": x.nivel_alerta_final}})
    for x in case.dysregulation_events:
        items.append({"timestamp": x.fecha_hora, "type": "dysregulation_event", "id": x.id_evento, "data": {"event_type": x.tipo_evento, "intensity": x.intensidad, "severity_level": x.severity_level, "trigger": x.detonante_gatillante, "strategy_result": x.resultado_estrategia}})
    return sorted(items, key=lambda x: (x["timestamp"], x["type"], x["id"]))
