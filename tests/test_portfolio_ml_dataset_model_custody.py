import pickle

from data_module import bounded_official_market_restatement as restatement
from data_module import ml_daily_price_revision_acceptance_preview as preview
from data_module import portfolio_ml_direct_numeric_store as direct
from data_module import portfolio_ml_dataset_assembler as assembler
from data_module import portfolio_ml_dataset_models as models
from ml_module import current_restated_research_bridge as bridge


def test_legacy_dataset_types_keep_original_pickle_path():
    types = (
        assembler._FeatureDefinition, assembler._FoldWindow, assembler._Label,
        assembler._CurrentValue, assembler._PortfolioStateReplayEntry,
        assembler._PortfolioStateReplay, assembler._TradeRestrictionEvent,
        assembler._CorporateActionCustody,
    )
    assert all(item.__module__ == "data_module.portfolio_ml_dataset_assembler" for item in types)
    source = assembler._FeatureDefinition("feature", "base", "table", "family", "source", 100, 7, "hash", "stock")
    restored = pickle.loads(pickle.dumps(source, protocol=4))
    assert type(restored) is assembler._FeatureDefinition
    assert restored == source


def test_extracted_label_math_is_source_pinned():
    path = "data_module/portfolio_ml_dataset_label_math.py"
    dependencies = direct._direct_computation_dependency_payload()
    pin = next(item for item in dependencies["files"] if item["path"] == path)
    assert pin["loaded_code_matches_source"] is True
    assert path in restatement._source_hashes()
    assert path in preview.CONTRACT_SOURCE_PATHS
    assert path in bridge._normalize_code_pins(bridge.capture_current_restated_training_code_pins())


def test_extracted_types_keep_old_entry_points_and_are_source_pinned():
    path = "data_module/portfolio_ml_dataset_models.py"
    assert assembler._FeatureDefinition is models._FeatureDefinition
    assert assembler._CorporateActionCustody is models._CorporateActionCustody
    dependencies = direct._direct_computation_dependency_payload()
    pin = next(item for item in dependencies["files"] if item["path"] == path)
    assert pin["loaded_code_matches_source"] is True
    assert path in restatement._source_hashes()
    assert path in preview.CONTRACT_SOURCE_PATHS
    code_pins = bridge.capture_current_restated_training_code_pins()
    assert path in bridge._normalize_code_pins(code_pins)


def test_direct_year_writer_is_reexported_and_source_pinned():
    from data_module import portfolio_ml_direct_year_writer as writer

    path = "data_module/portfolio_ml_direct_year_writer.py"
    assert direct._DirectYearWriter is writer._DirectYearWriter
    dependencies = direct._direct_computation_dependency_payload()
    pin = next(item for item in dependencies["files"] if item["path"] == path)
    assert pin["loaded_code_matches_source"] is True
    code_pins = bridge.capture_current_restated_training_code_pins()
    assert path in bridge._normalize_code_pins(code_pins)


def test_direct_custody_source_is_pinned():
    from data_module import portfolio_ml_direct_custody as custody

    path = "data_module/portfolio_ml_direct_custody.py"
    assert callable(custody.inspect_direct_checkpoint_provenance_impl)
    dependencies = direct._direct_computation_dependency_payload()
    pin = next(item for item in dependencies["files"] if item["path"] == path)
    assert pin["loaded_code_matches_source"] is True
    code_pins = bridge.capture_current_restated_training_code_pins()
    assert path in bridge._normalize_code_pins(code_pins)


def test_restated_invocation_is_reexported_and_source_pinned():
    from ml_module import current_restated_research_invocation as invocation

    path = "ml_module/current_restated_research_invocation.py"
    assert bridge.CurrentRestatedResearchInvocation is invocation.CurrentRestatedResearchInvocation
    assert bridge.CurrentRestatedResearchError is invocation.CurrentRestatedResearchError
    code_pins = bridge.capture_current_restated_training_code_pins()
    assert path in bridge._normalize_code_pins(code_pins)


def test_restated_model_validation_is_source_pinned():
    from ml_module import current_restated_model_validation as validation

    path = "ml_module/current_restated_model_validation.py"
    assert bridge._validate_model_bundle is validation._validate_model_bundle
    assert bridge._declared_estimator_classes is validation._declared_estimator_classes
    code_pins = bridge.capture_current_restated_training_code_pins()
    assert path in bridge._normalize_code_pins(code_pins)


def test_direct_module_lookup_is_source_pinned():
    from data_module import portfolio_ml_direct_module_custody as custody

    path = "data_module/portfolio_ml_direct_module_custody.py"
    assert direct._loaded_module_for_path is custody._loaded_module_for_path
    pin = next(item for item in direct._direct_computation_dependency_payload()["files"] if item["path"] == path)
    assert pin["loaded_code_matches_source"] is True
    code_pins = bridge.capture_current_restated_training_code_pins()
    assert path in bridge._normalize_code_pins(code_pins)
