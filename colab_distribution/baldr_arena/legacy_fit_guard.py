"""封鎖尚未接上 P0 持久擬合登錄的舊競技場訓練。"""


def reject_unregistered_legacy_fit() -> None:
    """保留唯讀功能；重新開放前須完成逐次事前登錄與驗證。"""
    raise RuntimeError("P0_LEGACY_FIT_BLOCKED: legacy library fitting has no durable pre-fit registration")
