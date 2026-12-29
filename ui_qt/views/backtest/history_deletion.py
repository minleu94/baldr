"""已確認的舊回測刪除批次及結果摘要。"""

from dataclasses import dataclass


@dataclass(frozen=True)
class HistoryDeletionResult:
    deleted_ids: tuple[str, ...]
    failed_names: tuple[str, ...]


def delete_history_runs(repository, run_ids, logger):
    deleted_ids = []
    failed_names = []
    for run_id in run_ids:
        if not run_id:
            continue
        run = repository.load_run(run_id)
        run_name = run.run_name if run else run_id
        try:
            if repository.delete_run(run_id):
                deleted_ids.append(run_id)
            else:
                failed_names.append(run_name)
        except Exception as exc:
            failed_names.append(run_name)
            logger.info("[BacktestView] 刪除回測結果失敗 %s: %s", run_id, exc)
    return HistoryDeletionResult(tuple(deleted_ids), tuple(failed_names))


def describe_history_deletion(result):
    deleted_count = len(result.deleted_ids)
    failed_count = len(result.failed_names)
    if not failed_count:
        message = "回測結果已刪除" if deleted_count == 1 else f"已刪除 {deleted_count} 個結果"
        return "information", "成功", message
    message = f"成功刪除 {deleted_count} 個結果\n失敗 {failed_count} 個結果"
    if failed_count <= 5:
        message += ":\n" + "\n".join(result.failed_names)
    else:
        message += ":\n" + "\n".join(result.failed_names[:5]) + f"\n... 還有 {failed_count - 5} 個"
    return "warning", "部分成功", message
