"""嚴格讀取已保存推薦回放，並核對來源於讀取前後未變。"""

from app_module.recommendation.composition import build_recommendation_composition
from app_module.recommendation.portfolio_result_reader import RecommendationPortfolioResultReader
from app_module.saved_strategy_rule_card import metadata_sha256


def read_exact_portfolio_result(config, research_run_service, metadata, *, cancel_callback=None):
    if config is None:
        raise RuntimeError("缺少讀取 R012 child 所需的應用程式設定")
    composition = build_recommendation_composition(config)
    reader = RecommendationPortfolioResultReader(research_run_service, composition.persistence)
    before = research_run_service.repository.get_metadata(metadata.run_id)
    if before is None or metadata_sha256(before) != metadata_sha256(metadata):
        raise ValueError("選取的 Registry 推薦回放來源已修訂")
    result = reader.read(metadata.run_id, check_cancel=cancel_callback)
    after = research_run_service.repository.get_metadata(metadata.run_id)
    if after is None or metadata_sha256(after) != metadata_sha256(metadata):
        raise ValueError("Registry 推薦回放讀取期間來源已修訂")
    return result
