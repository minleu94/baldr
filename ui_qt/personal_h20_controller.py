"""MainWindow 個人 H20 模型研究狀態、來源身份核驗與取消控制器（無 ui_qt.main 反向依賴）。"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

from app_module.research_session import ResearchStockContextDTO


class PersonalH20Controller:
    """集中管理個人 H20 保存清單、書籤重開、證據重核世代與背景 worker 狀態。"""

    def __init__(self) -> None:
        self.generation: int = 0
        self.cohort_generation: int = 0
        self.cancel_requested: bool = False
        self.worker: Any = None
        self.cohort_worker: Any = None
        self.bookmark_worker: Any = None
        self.return_worker: Any = None
        self.saved_context: Any = None
        self.saved_reference: Any = None
        self.saved_evidence: Any = None
        self.bookmark_origin: tuple[Any, ...] | None = None
        self.bookmark_evidence: Any = None
        self.cohort_reference: Any = None
        self.cohort_view: Any = None
        self.origin_view: Any = None
        self.research_origin: Any = None
        self.current_research_dialogs: dict[tuple[str, ...], Any] = {}

    def clear_product(self, workspace: Any = None) -> None:
        """作廢目前 H20 產品讀取世代、合作式取消進行中 worker 並清理呈現。"""

        self.generation += 1
        worker = self.worker
        if worker is not None:
            try:
                if hasattr(worker, "isRunning") and worker.isRunning():
                    worker.cancel(wait=False)
            except RuntimeError:
                pass
        self.saved_context = None
        self.saved_reference = None
        self.saved_evidence = None
        self.bookmark_evidence = None
        if workspace is not None:
            report_view = getattr(workspace, "report_view", None)
            clear_chart = getattr(report_view, "clear_personal_h20_price_chart", None)
            if callable(clear_chart):
                clear_chart()
            label = getattr(report_view, "personal_h20_label", None)
            if label is not None and hasattr(label, "setText"):
                label.setText("個人 H20 模型：等待此股受驗預測")
            clear_summary = getattr(workspace, "clear_personal_h20_saved_summary", None)
            if callable(clear_summary):
                clear_summary()

    def open_bookmark_state(
        self,
        value: object,
        *,
        shutdown_requested: bool,
        get_configuration: Callable[[], tuple[Path, Path]],
        on_open_context: Callable[[ResearchStockContextDTO], None],
        on_status_message: Callable[[str], None],
    ) -> ResearchStockContextDTO | None:
        """只沿收藏控制項已核的原版本開啟歷史研究。"""

        from app_module.recommendation.personal_h20_bookmark_product_evidence import (
            project_personal_h20_bookmark_product_evidence,
        )
        from app_module.recommendation.personal_h20_research_bookmark import (
            PersonalH20ResearchBookmarkState,
        )

        if not isinstance(value, PersonalH20ResearchBookmarkState) or shutdown_requested:
            return None
        try:
            project_personal_h20_bookmark_product_evidence(value)
            market_root, config_path = get_configuration()
        except (OSError, TypeError, ValueError) as exc:
            on_status_message("原 H20 收藏無法核驗：" + str(exc)[:300])
            return None
        bookmark, row = value.bookmark, value.selected_row
        context = ResearchStockContextDTO(
            stock_code=row.symbol,
            decision_date=bookmark.decision_date,
            data_date=row.source_date or "",
            result_id="",
            identity_status="personal_research_only",
            source_snapshot_id=bookmark.cycle_id,
            source_snapshot_hash=bookmark.manifest_sha256,
            profile_id=bookmark.source_candidate_id,
            source_id=bookmark.bookmark_id,
            source_version=bookmark.source_contract_hash,
            source_kind="personal_h20_research_bookmark",
            source_label="原版本個人 H20 研究收藏；效果與自然結果尚待核驗",
            source_workspace="watchlist",
        )
        self.bookmark_origin = (context, value, market_root, config_path)
        on_open_context(context)
        return context

    def bookmark_origin_for_context(
        self,
        context: object,
        *,
        get_configuration: Callable[[], tuple[Path, Path]],
    ) -> tuple[Any, ...] | None:
        """核對書籤來源的 10 項精確欄位與設定錨點。"""

        from app_module.recommendation.personal_h20_research_bookmark import (
            PersonalH20ResearchBookmarkState,
        )

        origin = self.bookmark_origin
        if (
            getattr(context, "source_kind", None) != "personal_h20_research_bookmark"
            or not isinstance(origin, tuple)
            or len(origin) != 4
            or origin[0] != context
            or not isinstance(origin[1], PersonalH20ResearchBookmarkState)
        ):
            return None
        bookmark = origin[1].bookmark
        try:
            configured = get_configuration() == (origin[2], origin[3])
        except (OSError, TypeError, ValueError):
            configured = False
        if (
            not configured
            or getattr(context, "source_workspace", None) != "watchlist"
            or getattr(context, "stock_code", None) != bookmark.stock_code
            or getattr(context, "source_id", None) != bookmark.bookmark_id
            or getattr(context, "source_snapshot_hash", None) != bookmark.manifest_sha256
            or getattr(context, "source_snapshot_id", None) != bookmark.cycle_id
            or getattr(context, "source_version", None) != bookmark.source_contract_hash
            or getattr(context, "profile_id", None) != bookmark.source_candidate_id
            or getattr(context, "decision_date", None) != bookmark.decision_date
        ):
            return None
        return origin

    def saved_origin_for_context(
        self,
        context: object,
        *,
        get_configuration: Callable[[], tuple[Path, Path]],
    ) -> tuple[object, object] | None:
        """只接受目前已核驗母體中精確選取的保存 H20 列。"""

        from app_module.recommendation.personal_h20_product_evidence import (
            PersonalH20ProductReference,
        )
        from app_module.recommendation.personal_h20_research_cohort import (
            PersonalH20ResearchSelection,
        )

        if getattr(context, "source_kind", None) != "personal_h20_saved_cohort":
            return None
        origin = self.research_origin
        if not isinstance(origin, tuple) or len(origin) != 3 or origin[0] != context:
            return None
        _, selection, reference = origin
        if not isinstance(selection, PersonalH20ResearchSelection) or not isinstance(
            reference, PersonalH20ProductReference
        ):
            return None
        try:
            market_root, _config_path = get_configuration()
            activation = reference.activation
            pins_match = (
                getattr(context, "source_workspace", None) == "recommendation"
                and getattr(context, "identity_status", None) == "personal_research_only"
                and getattr(context, "stock_code", None) == selection.symbol
                and getattr(context, "source_id", None) == selection.prediction_id
                and getattr(context, "source_snapshot_id", None)
                == selection.cycle_id
                == reference.cycle_id
                and getattr(context, "source_snapshot_hash", None)
                == selection.manifest_sha256
                == reference.manifest_sha256
                and getattr(context, "profile_id", None)
                == selection.candidate_id
                == activation.candidate_id
                and getattr(context, "source_version", None)
                == selection.contract_hash
                == activation.model_contract_hash
                and getattr(context, "decision_date", None) == reference.decision_date
                and bool(getattr(context, "data_date", None))
                and len(selection.capture_sha256) == 71
                and selection.capture_sha256.startswith("sha256:")
                and all(
                    char in "0123456789abcdef" for char in selection.capture_sha256[7:]
                )
                and activation.enabled
                and Path(activation.market_root) == market_root
            )
        except (AttributeError, OSError, TypeError, ValueError):
            return None
        return (selection, reference) if pins_match else None

    @staticmethod
    def saved_feature_date(
        context: object,
        selection: object,
        reference: object,
        *,
        cohort: object,
    ) -> str:
        """從同一份已核驗 cohort 回填預測特徵日，不猜測缺失日期。"""

        if cohort is None or (
            getattr(cohort, "manifest_sha256", None) != getattr(selection, "manifest_sha256", None)
            or getattr(cohort, "manifest_sha256", None) != getattr(reference, "manifest_sha256", None)
            or getattr(cohort, "candidate_id", None) != getattr(selection, "candidate_id", None)
            or getattr(cohort, "contract_hash", None) != getattr(selection, "contract_hash", None)
            or getattr(cohort, "cycle_id", None) != getattr(selection, "cycle_id", None)
            or getattr(cohort, "decision_date", None) != getattr(reference, "decision_date", None)
        ):
            return ""
        for row in getattr(cohort, "rows", ()):
            if row.symbol != getattr(selection, "symbol", None):
                continue
            feature_date = str(row.feature_as_of_date or "")
            if (
                row.status != "available"
                or row.sample_id != getattr(selection, "sample_id", None)
                or row.prediction_id != getattr(selection, "prediction_id", None)
                or row.capture_sha256 != getattr(selection, "capture_sha256", None)
                or row.decision_date != getattr(context, "decision_date", None)
                or row.source_date != getattr(context, "data_date", None)
                or not feature_date
            ):
                return ""
            try:
                if date.fromisoformat(feature_date) >= date.fromisoformat(
                    str(getattr(context, "decision_date", ""))
                ):
                    return ""
            except (TypeError, ValueError):
                return ""
            return feature_date
        return ""

    def cancel_all_workers(self) -> None:
        """關閉視窗時合作式取消所有活躍 H20 背景讀取並作廢世代。"""

        self.generation += 1
        self.cohort_generation += 1
        self.cancel_requested = True
        for worker in (
            self.worker,
            self.cohort_worker,
            self.bookmark_worker,
            self.return_worker,
        ):
            if worker is not None and hasattr(worker, "isRunning") and worker.isRunning():
                worker.cancel(cooperative=True, wait=False)
