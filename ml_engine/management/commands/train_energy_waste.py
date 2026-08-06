"""
Axe 3 — Entraîne, compare et publie les modèles d'anticipation du gaspillage.

Exemples :
  py -3.11 manage.py train_energy_waste
  py -3.11 manage.py train_energy_waste --source both --days 45
  py -3.11 manage.py train_energy_waste --no-dl --hours 336 --rooms 3
  py -3.11 manage.py train_energy_waste --epochs 80 --champion gru_multitask
"""
import json

from django.core.management.base import BaseCommand, CommandError

from ml_engine.energy_waste import (
    DEFAULT_META_PATH,
    DEFAULT_MODEL_PATH,
    HORIZON_STEPS,
    STEP_MINUTES,
    WINDOW_STEPS,
    run_full_pipeline,
)
from ml_engine.energy_waste_service import reload_bundle
from ml_engine.models import EnergyWasteModelRegistry

# Les baselines servent de référence comparative ; seuls ces modèles sont
# réellement servis en production et peuvent devenir champion.
SERVABLE_KINDS = ("rf_multitask", "gru_multitask")


class Command(BaseCommand):
    help = "Entraîne baselines + multi-tâches (RF/GRU) pour l'anticipation énergétique"

    def add_arguments(self, parser):
        parser.add_argument(
            "--source",
            choices=["sim", "db", "both"],
            default="sim",
            help="Origine des données : simulation, historique réel, ou les deux",
        )
        parser.add_argument("--hours", type=int, default=24 * 28,
                            help="Heures simulées par pièce")
        parser.add_argument("--rooms", type=int, default=4,
                            help="Nombre de pièces simulées")
        parser.add_argument("--days", type=int, default=30,
                            help="Profondeur d'historique réel (jours)")
        parser.add_argument("--building-id", type=int, default=None,
                            help="Restreindre l'historique réel à un bâtiment")
        parser.add_argument("--seed", type=int, default=42)
        parser.add_argument("--epochs", type=int, default=60,
                            help="Époques maximales du modèle séquentiel")
        parser.add_argument("--no-dl", action="store_true",
                            help="Ne pas entraîner le modèle profond")
        parser.add_argument(
            "--champion",
            choices=list(SERVABLE_KINDS),
            default=None,
            help="Forcer le modèle servi au lieu de la sélection automatique",
        )

    def handle(self, *args, **options):
        self.stdout.write(
            f"Axe 3 — entraînement (source={options['source']}, "
            f"fenêtre {WINDOW_STEPS * STEP_MINUTES} min, "
            f"horizon {HORIZON_STEPS * STEP_MINUTES} min)…"
        )

        try:
            report = run_full_pipeline(
                n_hours=options["hours"],
                n_rooms=options["rooms"],
                seed=options["seed"],
                source=options["source"],
                days=options["days"],
                building_id=options["building_id"],
                with_dl=not options["no_dl"],
                epochs=options["epochs"],
                save=True,
            )
        except RuntimeError as exc:
            raise CommandError(str(exc)) from exc

        dataset = report.get("dataset", {})
        self.stdout.write(
            f"Jeu de données : {dataset.get('rows')} fenêtres, "
            f"{dataset.get('groups')} pièces, "
            f"{float(dataset.get('positive_rate') or 0):.1%} de positifs"
        )
        if report.get("deep_error"):
            self.stdout.write(
                self.style.WARNING(f"Modèle profond ignoré — {report['deep_error']}")
            )

        comparison = report.get("comparison", {})
        self._print_comparison(comparison)

        champion = options["champion"] or report.get("champion")
        if champion not in SERVABLE_KINDS:
            # Une baseline a gagné la comparaison : on sert quand même le
            # multi-tâches, seul modèle capable de fournir T et occupation.
            self.stdout.write(
                self.style.WARNING(
                    f"Comparaison remportée par « {champion} » (référence non servie) "
                    "→ le modèle servi reste rf_multitask"
                )
            )
            champion = "rf_multitask"

        registry = self._register(comparison, champion, report, options)
        reload_bundle()

        self.stdout.write(
            self.style.SUCCESS(
                f"Champion servi : {champion} "
                f"(F1={registry.f1}, F1 débuts={registry.f1_onset}, "
                f"délai={registry.lead_mean_minutes} min)"
            )
        )
        self.stdout.write(f"Artefacts : {DEFAULT_MODEL_PATH.parent}")
        self.stdout.write(f"Métadonnées : {DEFAULT_META_PATH}")

    # ------------------------------------------------------------------
    def _print_comparison(self, comparison):
        self.stdout.write("")
        self.stdout.write(self.style.MIGRATE_HEADING("Comparaison (segment de test)"))
        header = (
            f"{'modèle':22s} {'F1':>7s} {'F1 début':>9s} {'PR-AUC':>7s} "
            f"{'délai':>7s} {'anticip.':>9s} {'MAE T':>7s}"
        )
        self.stdout.write(header)
        self.stdout.write("-" * len(header))
        for name, metrics in comparison.items():
            waste = metrics.get("waste", {})
            onset = metrics.get("waste_onset") or {}
            ant = metrics.get("anticipation", {})
            self.stdout.write(
                f"{name:22s} "
                f"{self._num(waste.get('f1')):>7s} "
                f"{self._num(onset.get('f1')):>9s} "
                f"{self._num(waste.get('pr_auc')):>7s} "
                f"{self._num(ant.get('lead_mean_min'), ' min'):>7s} "
                f"{self._num(ant.get('anticipated_pct'), ' %'):>9s} "
                f"{self._num(metrics.get('temp_mae')):>7s}"
            )
        self.stdout.write("")

    @staticmethod
    def _num(value, suffix=""):
        return "—" if value is None else f"{value}{suffix}"

    def _register(self, comparison, champion, report, options):
        """Historise chaque modèle comparé et active le champion."""
        from ml_engine.energy_waste_dl import DEFAULT_DL_PATH

        created = {}
        for kind, metrics in comparison.items():
            waste = metrics.get("waste", {})
            onset = metrics.get("waste_onset") or {}
            ant = metrics.get("anticipation", {})
            artifact = ""
            if kind == "rf_multitask":
                artifact = str(DEFAULT_MODEL_PATH)
            elif kind == "gru_multitask":
                artifact = str(DEFAULT_DL_PATH)

            created[kind] = EnergyWasteModelRegistry.objects.create(
                kind=kind,
                method=metrics.get("model") or kind,
                artifact_path=artifact,
                meta_path=str(DEFAULT_META_PATH),
                source=options["source"],
                window_steps=WINDOW_STEPS,
                horizon_steps=HORIZON_STEPS,
                step_minutes=STEP_MINUTES,
                temp_threshold=report.get("temp_threshold", 26.0),
                decision_threshold=metrics.get("threshold") or 0.5,
                f1=waste.get("f1"),
                precision=waste.get("precision"),
                recall=waste.get("recall"),
                roc_auc=waste.get("auc"),
                pr_auc=waste.get("pr_auc"),
                f1_onset=onset.get("f1"),
                temp_mae=metrics.get("temp_mae"),
                occ_mae=metrics.get("occ_mae"),
                lead_mean_minutes=ant.get("lead_mean_min"),
                anticipated_pct=ant.get("anticipated_pct"),
                n_train=metrics.get("n_train", 0),
                n_val=metrics.get("n_val", 0),
                n_test=metrics.get("n_test", 0),
                metrics=json.loads(json.dumps(metrics, default=str)),
                notes=f"Entraînement {options['source']} — {dataset_note(report)}",
            )

        registry = created.get(champion) or created[next(iter(created))]
        registry.activate()
        # Le fichier de métadonnées pilote le chargement hors base : il doit
        # désigner le même champion que le registre.
        self._sync_meta_champion(champion)
        return registry

    @staticmethod
    def _sync_meta_champion(champion):
        from ml_engine.energy_waste import load_meta, save_meta

        meta = load_meta()
        if meta and meta.get("champion") != champion:
            meta["champion"] = champion
            save_meta(meta)


def dataset_note(report):
    dataset = report.get("dataset", {})
    return (
        f"{dataset.get('rows')} fenêtres / {dataset.get('groups')} pièces / "
        f"positifs {dataset.get('positive_rate')}"
    )
