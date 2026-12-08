"""Windows x64 可攜資料夾；不收集資料、私人模型或 QA 輸出。"""
from pathlib import Path
import importlib.util
from PyInstaller.utils.hooks import collect_submodules, collect_data_files, copy_metadata

root = Path(SPECPATH).parent
packages = ['ui_qt', 'app_module', 'data_module', 'analysis_module', 'backtest_module',
            'decision_module', 'portfolio_module', 'runtime', 'ml_module']
hidden = []
datas = []
build_metadata = root / 'application_build.json'
dependency_lock = root / 'packaging' / 'windows-dependencies.lock.json'
if not build_metadata.is_file() or not dependency_lock.is_file():
    raise ValueError('請透過 build_windows.py --commit 建置，需固定來源與依賴 metadata')
datas += [(str(build_metadata), '.'), (str(dependency_lock), 'packaging')]
# 明確收納 Lightweight Charts 離線資產及授權，不依賴測試暫存目錄。
chart_assets = (
    'ui_qt/assets/lightweight-charts.standalone.production.js',
    'ui_qt/assets/lightweight-charts.LICENSE',
    'ui_qt/assets/lightweight-charts.NOTICE',
    'ui_qt/widgets/lightweight_stock_chart.html',
    'ui_qt/widgets/realtime_minute_chart.html',
)
for relative_path in chart_assets:
    source_path = root / relative_path
    if not source_path.is_file():
        raise ValueError(f'Lightweight Charts asset 缺件：{source_path}')
    datas.append((str(source_path), str(Path(relative_path).parent)))
# 保存原計算來源供research fingerprint讀取，沿application_build metadata核hash。
for kernel_name in ('technical_indicators.py', 'indicator_kernels.py'):
    kernel = root / 'analysis_module' / 'technical_analysis' / kernel_name
    if not kernel.is_file():
        raise ValueError('研究kernel source缺件，拒絕建立無法核驗的candidate')
    datas.append((str(kernel), 'analysis_module/technical_analysis'))
# 單股回測會封存實際執行來源SHA；frozen版須保留相同原始檔，不能省略來源守衛。
for relative_source in (
    'decision_module/strategies/baseline_score_executor.py',
    'decision_module/score_threshold_policy.py',
    'backtest_module/broker_simulator.py',
    'app_module/backtest_service.py',
    'decision_module/strategies/stable_conservative_executor.py',
    'decision_module/strategies/momentum_aggressive_executor.py',
    'analysis_module/technical_analysis/causal_score_input.py',
    'decision_module/indicator_reuse.py',
    'decision_module/strategy_configurator.py',
    'decision_module/scoring_engine.py',
    'decision_module/causal_score_pipeline.py',
    'ui_qt/views/backtest/research_run_metadata.py',
    'decision_module/strategies/baldr_bollinger_executor.py',
    'decision_module/strategies/baldr_bollinger_contract.py',
    'decision_module/strategies/baldr_bollinger_squeeze_executor.py',
    'decision_module/strategies/baldr_bollinger_squeeze_contract.py',
    'decision_module/strategies/baldr_vcp_contract.py',
    'decision_module/strategies/baldr_vcp_executor.py',
    'app_module/vcp_rule_card.py',
    'ui_qt/views/backtest/vcp_execution_source.py',
    'decision_module/strategies/baldr_w_bottom_executor.py',
    'decision_module/strategies/baldr_w_bottom_contract.py',
    'decision_module/strategies/baldr_ma_alignment_executor.py',
    'decision_module/strategies/baldr_ma_alignment_contract.py',
    'analysis_module/pattern_analysis/causal_w_bottom.py',
    'analysis_module/technical_analysis/technical_date_support.py',
    'backtest_module/conservative_fill_policy.py',
    'financial_module/units.py',
):
    source = root / relative_source
    if not source.is_file():
        raise ValueError('單股回測規則來源缺件，拒絕建立無法封存的candidate')
    datas.append((str(source), str(source.parent.relative_to(root))))
for package in packages:
    for path in (root / package).rglob('*.py'):
        if '__pycache__' in path.parts or 'tests' in path.parts:
            continue
        relative = path.relative_to(root).with_suffix('')
        hidden.append('.'.join(relative.parts).removesuffix('.__init__'))
    for path in (root / package).rglob('*'):
        if path.suffix in ('.png', '.ico', '.qss', '.json') and 'tests' not in path.parts and 'outputs' not in path.parts:
            datas.append((str(path), str(path.parent.relative_to(root))))
# 原子程序仍核對腳本存在；保留正式 script source，不收 experiments／QA。
for path in (root / 'scripts').rglob('*'):
    if path.is_file() and path.suffix in ('.py', '.json') and 'experiments' not in path.parts and not path.name.startswith(('qa_', 'test_')) and not path.name.endswith('task_registration_plan.json'):
        datas.append((str(path), str(path.parent.relative_to(root))))
        if path.suffix == '.py':
            hidden.append('.'.join(path.relative_to(root).with_suffix('').parts))
for package in ('sklearn', 'scipy', 'talib', 'fubon_neo', 'fugle_marketdata'):
    hidden += collect_submodules(package, filter=lambda name: not any(part in ('tests', 'testing') for part in name.split('.')))
hidden += ['keyring.backends.Windows', 'keyring.backends.chainer']
for package in ('sklearn', 'talib', 'matplotlib'):
    datas += collect_data_files(package)
for package in ('scikit-learn', 'TA-Lib', 'joblib', 'keyring'):
    datas += copy_metadata(package)
a = Analysis([str(root / 'baldr_launcher.py')], pathex=[str(root)], binaries=[], datas=datas,
             hiddenimports=hidden, hookspath=[], runtime_hooks=[], excludes=['PyQt5', 'PyQt6', 'PySide2', 'pytest', 'IPython', 'jupyter', 'notebook'], noarchive=False)
# 本專案是 onedir；共同 launcher 在 matplotlib 匯入前建立並設定外部
# MPLCONFIGDIR。移除只為 onefile 字型路徑建立隨機暫存目錄的 hook，
# 保留使用者明示值／runtime 預設，避免覆寫 Python 與子程序的同一設定。
mpl_hooks = [entry for entry in a.scripts if entry[0] == 'pyi_rth_mplconfig']
if len(mpl_hooks) != 1:
    raise ValueError('PyInstaller matplotlib runtime hook 形狀改變，需重新覆核共同設定')
a.scripts = [entry for entry in a.scripts if entry[0] != 'pyi_rth_mplconfig']
# Python 3.11 的 14.38 runtime 比 Qt 6.10 wheel 的 14.44 舊；
# Windows 會重用先載入 DLL，同名 C++ runtime 必須沿同份官方 wheel。
qt_dir = Path(importlib.util.find_spec('PySide6').origin).parent
crt = {path.name.lower(): path for path in qt_dir.glob('*.dll')
       if path.name.lower().startswith(('msvcp140', 'vcruntime140', 'concrt140'))}
a.binaries = [(dest, str(crt.get(Path(dest).name.lower(), Path(source))), kind)
              for dest, source, kind in a.binaries]
a.binaries += [(path.name, str(path), 'BINARY') for path in crt.values()
               if not any(dest.lower() == path.name.lower() for dest, source, kind in a.binaries)]
# Qt 6.10 使用 Windows 系統 ICU 的未加版本符號；不可打包 PATH 中
# Poppler 的 ICU78（符號帶 _78），否則遮蔽系統 DLL 並造成 Qt 載入失敗。
a.binaries = [(dest, source, kind) for dest, source, kind in a.binaries
              if Path(dest).name.lower() not in ('icuuc.dll', 'icudt78.dll')]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='baldr', debug=False,
          bootloader_ignore_signals=False, strip=False, upx=False, console=False,
          icon=str(root / 'ui_qt/app_icon.png'))
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='baldr')
