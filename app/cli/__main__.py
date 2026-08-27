import argparse
import sys
from datetime import UTC, datetime
from pathlib import Path
import pandas as pd
from sqlalchemy import select
from app.db.session import SessionLocal
from app.core.config import settings
from app.models import Case, DataOrigin, DailyFollowup, DysregulationEvent, DysregulationTriggerReport, DysregulationTriggerTag, Goal, ProfessionalSession
from app.synthetic.service import clear_synthetic, generate_synthetic
from app.prediction.training import train_model
from app.services.trigger_analysis import trigger_analyzer
from app.services.tag_quality import summarize_tag_quality
from app.services.ai_usage import summarize_openai_usage
from app.services.training_data_audit import audit_training_data
from app.services.dysregulation_severity import severity_level_from_intensity
from app.services.timezone import to_utc_naive

FILES = {
    "cases": ("1_casos_anonimizados.csv", ["id_caso", "rango_edad", "diagnostico_principal", "perfil_sensorial_predominante"]),
    "goals": ("2_programas_y_objetivos.csv", ["id_objetivo", "id_caso", "profesion_responsable", "area_intervencion", "descripcion_objetivo", "estado_objetivo"]),
    "sessions": ("3_sesiones_profesionales.csv", ["id_sesion", "id_caso", "fecha_sesion", "profesion", "estado_asistencia", "nivel_alerta_inicial", "actividades_realizadas", "nivel_alerta_final", "observaciones_profesional"]),
    "daily": ("4_seguimiento_diario_tutor.csv", ["id_registro_diario", "id_caso", "fecha", "calidad_sueno", "modo_despertar", "adherencia_medicacion", "estado_gastrointestinal", "nivel_regulacion_general_dia"]),
    "events": ("5_eventos_desregulacion_tutor.csv", ["id_evento", "id_caso", "fecha_hora", "tipo_evento", "intensidad", "detonante_gatillante", "estrategia_calma_aplicada", "resultado_estrategia"]),
}

def read_data(directory: Path):
    frames = {}
    for key, (filename, columns) in FILES.items():
        path = directory / filename
        if not path.is_file(): raise ValueError(f"Falta archivo requerido: {path}")
        try: frame = pd.read_csv(path, sep=";", encoding="utf-8-sig", dtype=str, keep_default_na=False)
        except Exception as exc: raise ValueError(f"No se pudo leer {path}: {exc}") from exc
        missing = [c for c in columns if c not in frame.columns]
        if missing: raise ValueError(f"{filename}: faltan columnas: {', '.join(missing)}")
        if frame[columns].isna().any().any() or (frame[columns] == "").any().any(): raise ValueError(f"{filename}: hay valores vacíos")
        frames[key] = frame[columns]
    for key, column, fmt in [("sessions", "fecha_sesion", "%Y-%m-%d"), ("daily", "fecha", "%Y-%m-%d"), ("events", "fecha_hora", "%Y-%m-%d %H:%M")]:
        parsed = pd.to_datetime(frames[key][column], format=fmt, errors="coerce")
        if parsed.isna().any(): raise ValueError(f"{FILES[key][0]}: fecha inválida en {column}")
        frames[key][column] = parsed
    case_ids = set(frames["cases"]["id_caso"])
    for key in ("goals", "sessions", "daily", "events"):
        unknown = sorted(set(frames[key]["id_caso"]) - case_ids)
        if unknown: raise ValueError(f"{FILES[key][0]}: id_caso inexistente: {', '.join(unknown)}")
    return frames

def import_data(directory: Path):
    frames = read_data(directory)
    counts = {}
    with SessionLocal.begin() as db:
        for row in frames["cases"].itertuples(index=False):
            db.merge(Case(id_caso=row.id_caso, rango_edad=row.rango_edad, diagnostico_principal=row.diagnostico_principal, perfil_sensorial_predominante=row.perfil_sensorial_predominante, data_origin=DataOrigin.REAL))
        for key, model, id_col in [("goals", Goal, "id_objetivo"), ("sessions", ProfessionalSession, "id_sesion"), ("daily", DailyFollowup, "id_registro_diario"), ("events", DysregulationEvent, "id_evento")]:
            for row in frames[key].itertuples(index=False):
                values = row._asdict()
                if key == "events":
                    timestamp = values["fecha_hora"]
                    if hasattr(timestamp, "to_pydatetime"):
                        timestamp = timestamp.to_pydatetime()
                    values["fecha_hora"] = to_utc_naive(timestamp)
                    values["severity_level"] = severity_level_from_intensity(values["intensidad"])
                db.merge(model(**values))
            counts[key] = len(frames[key])
        counts["cases"] = len(frames["cases"])
    return counts


def analyze_historical_triggers() -> dict:
    analyzed_count = 0
    tag_count = 0
    analyzer = trigger_analyzer()
    with SessionLocal.begin() as db:
        events = db.scalars(
            select(DysregulationEvent).where(
                DysregulationEvent.detonante_gatillante.is_not(None),
                DysregulationEvent.detonante_gatillante != "",
                ~DysregulationEvent.trigger_report.has(),
            )
        ).all()
        for event in events:
            result = analyzer.analyze(event.detonante_gatillante or "")
            recorded_at = event.fecha_hora
            report = DysregulationTriggerReport(
                case_id=event.id_caso,
                event_id=event.id_evento,
                raw_text=event.detonante_gatillante or "",
                reported_by_type="OTHER",
                observed_at=event.fecha_hora,
                recorded_at=recorded_at,
                analysis_status=result.status,
                analysis_model=result.model,
                analysis_version=result.version,
                created_at=recorded_at,
                updated_at=datetime.now(UTC).replace(tzinfo=None),
            )
            report.tags.extend(
                DysregulationTriggerTag(
                    tag=item.tag,
                    confidence=item.confidence,
                    extractor=result.extractor,
                    created_at=recorded_at,
                )
                for item in result.tags
            )
            db.add(report)
            analyzed_count += 1
            tag_count += len(result.tags)
    return {"events_analyzed": analyzed_count, "tags_created": tag_count}

def main():
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    imp = sub.add_parser("import-data"); imp.add_argument("--dir", required=True, type=Path)
    gen = sub.add_parser("generate-synthetic")
    gen.add_argument("--cases", required=True, type=int)
    gen.add_argument("--days", required=True, type=int)
    gen.add_argument("--seed", required=True, type=int)
    sub.add_parser("clear-synthetic")
    train = sub.add_parser("train-model")
    train.add_argument("--source", choices=("SYNTHETIC", "REAL", "COMBINED"), default="SYNTHETIC")
    train.add_argument("--seed", type=int, default=42)
    train.add_argument("--artifacts-dir", type=Path, default=Path("artifacts"))
    sub.add_parser("analyze-historical-triggers")
    sub.add_parser("audit-tags")
    sub.add_parser("ai-usage")
    audit_training = sub.add_parser("audit-training-data")
    audit_training.add_argument("--source", choices=("SYNTHETIC", "REAL", "COMBINED"), default="REAL")
    args = parser.parse_args()
    try:
        if args.command == "import-data":
            counts = import_data(args.dir)
            label = "Importación completada:"
        elif args.command == "generate-synthetic":
            counts = generate_synthetic(args.cases, args.days, args.seed)
            label = "Generación sintética completada:"
        elif args.command == "analyze-historical-triggers":
            counts = analyze_historical_triggers()
            label = "Análisis histórico de detonantes completado:"
        elif args.command == "audit-tags":
            with SessionLocal() as db:
                counts = summarize_tag_quality(db)
            label = "AuditorÃ­a de tags:"
        elif args.command == "ai-usage":
            counts = summarize_openai_usage(settings.openai_usage_log)
            label = "Consumo estimado de OpenAI:"
        elif args.command == "audit-training-data":
            with SessionLocal() as db:
                counts = audit_training_data(db, args.source)
            label = "AuditorÃ­a de datos de entrenamiento:"
        else:
            if args.command == "clear-synthetic":
                counts = {"cases_removed": clear_synthetic()}
                label = "Limpieza sintética completada:"
            else:
                with SessionLocal() as db:
                    counts = train_model(db, args.source, args.seed, args.artifacts_dir)
                label = "Entrenamiento completado:"
    except (ValueError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr); raise SystemExit(1)
    print(label); [print(f"  {key}: {value}") for key, value in counts.items()]
if __name__ == "__main__": main()
