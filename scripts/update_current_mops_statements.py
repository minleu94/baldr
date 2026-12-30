"""受控取得兩市場MOPS現況財報，保存原件後正規化並追加非PIT觀測。"""
from __future__ import annotations
import argparse
from collections.abc import Iterable, Mapping
from datetime import datetime,timezone
import hashlib,json,os,sqlite3,stat,sys,time
from pathlib import Path
from typing import Any
from uuid import uuid4
import requests

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from data_module.mops_current_statement_html import STATEMENTS,parse_current_statement_html
from data_module.current_fundamental_snapshots import insert_observations
from data_module.scheduled_research_acquisition_binding import read_bound_json, _read_stable_bytes
from data_module.scheduled_research_acquisition_binding import verify_weekly_acquisition

DEFAULT_RETAIN_MOPS_BACKUPS = 2
_REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


def _prune_old_mops_statement_backups(
    output_root: Path,
    *,
    retain_latest: int = DEFAULT_RETAIN_MOPS_BACKUPS,
    protected_dirs: Iterable[Path] = (),
) -> dict[str, Any]:
    """寫入並讀回驗證成功後，滾動保留最近 N 份 before.sqlite，保留所有收據與正規化 JSON。"""
    if isinstance(retain_latest, bool) or not isinstance(retain_latest, int) or retain_latest < 1:
        raise ValueError("retain_latest 必須是正整數")
    protected = {Path(p).resolve() for p in protected_dirs}
    candidates: list[tuple[float, str, Path]] = []
    errors: list[str] = []
    if output_root.is_dir():
        for entry in os.scandir(output_root):
            if not entry.name.startswith("current-mops-statements-"):
                continue
            try:
                st = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            if stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & _REPARSE_POINT:
                continue
            if not stat.S_ISDIR(st.st_mode):
                continue
            run_dir = Path(entry.path)
            backup = run_dir / "before.sqlite"
            if not backup.is_file():
                continue
            if run_dir.resolve() not in protected:
                receipt_path = run_dir / "receipt.json"
                if not receipt_path.is_file():
                    continue
                try:
                    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
                except (OSError, UnicodeError, json.JSONDecodeError):
                    continue
                if (
                    not isinstance(receipt, dict)
                    or receipt.get("status") != "applied"
                    or receipt.get("readback_verified") is not True
                ):
                    continue
            try:
                bst = os.lstat(backup)
                if stat.S_ISLNK(bst.st_mode) or getattr(bst, "st_file_attributes", 0) & _REPARSE_POINT:
                    continue
                candidates.append((bst.st_mtime, run_dir.name, run_dir))
            except OSError as exc:
                errors.append(f"{backup}:{type(exc).__name__}")
    candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
    pruned_backups: list[str] = []
    reclaimed_bytes = 0
    for _mtime, _name, run_dir in candidates[retain_latest:]:
        if run_dir.resolve() in protected:
            continue
        backup = run_dir / "before.sqlite"
        try:
            sz = backup.stat().st_size
            backup.unlink()
            reclaimed_bytes += sz
            pruned_backups.append(str(backup))
            for sidecar_suffix in ("-wal", "-shm"):
                sidecar = run_dir / f"before.sqlite{sidecar_suffix}"
                if sidecar.is_file():
                    reclaimed_bytes += sidecar.stat().st_size
                    sidecar.unlink()
        except OSError as exc:
            errors.append(f"{backup}:{type(exc).__name__}")
    return {
        "retain_latest": retain_latest,
        "retained_count": min(len(candidates), retain_latest),
        "pruned_count": len(pruned_backups),
        "reclaimed_bytes": reclaimed_bytes,
        "pruned_backups": pruned_backups,
        "errors": errors,
    }


def _fetch_statement_body(url: str, params: dict[str, str], root: Path, name: str, receipt: dict[str, object]) -> tuple[bytes, datetime]:
    """只對暫時性連線或 gateway 問題補試，各次原件與時鐘獨立保存。"""
    attempts: list[dict[str, object]] = []
    receipt['attempts'] = attempts
    for attempt in range(3):
        detail: dict[str, object] = {'attempt': attempt + 1, 'started_at': datetime.now(timezone.utc).isoformat()}
        retryable = False
        try:
            with requests.post(url, data=params, timeout=(10, 30), stream=True, allow_redirects=False) as response:
                chunks = []
                size = 0
                for chunk in response.iter_content(65536):
                    size += len(chunk)
                    if size > 32*1024*1024:
                        raise ValueError('官方回應超過有界上限')
                    chunks.append(chunk)
                body = b''.join(chunks)
                completed = datetime.now(timezone.utc)
                raw = root / f'{name}.attempt-{attempt + 1}.html'
                raw.write_bytes(body)
                detail.update(http_status=response.status_code, final_url=response.url, bytes=size,
                              sha256=hashlib.sha256(body).hexdigest(), raw_file=str(raw),
                              response_body_completed_at=completed.isoformat())
                receipt.update({key: value for key, value in detail.items() if key not in {'started_at', 'attempt'}})
                if response.status_code != 200:
                    retryable = response.status_code in {429, 500, 502, 503, 504, 520, 522, 524, 525}
                    response.raise_for_status()
                    raise ValueError('MOPS response was not HTTP 200')
                if response.url != url:
                    raise ValueError('MOPS response final URL differs from the requested endpoint')
                canonical = root / f'{name}.html'
                canonical.write_bytes(body)
                receipt['raw_file'] = str(canonical)
                attempts.append(dict(detail, status='captured'))
                return body, completed
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as exc:
            retryable = True
            error = exc
        except Exception as exc:
            error = exc
        attempts.append(dict(detail, status='failed', error_type=type(error).__name__, reason=str(error)))
        if not retryable or attempt == 2:
            raise error
        time.sleep((5, 15)[attempt])
    raise RuntimeError('MOPS retry loop exhausted')


def main(argv:list[str]|None=None)->int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--period')
    parser.add_argument('--output-root',required=True,type=Path)
    parser.add_argument('--db-path',type=Path)
    parser.add_argument('--apply',action='store_true')
    parser.add_argument('--confirm')
    parser.add_argument('--captured-run',type=Path)
    parser.add_argument('--include-monthly',action='store_true')
    parser.add_argument('--parent-weekly-root',type=Path)
    parser.add_argument('--status-path',type=Path)
    parser.add_argument('--monthly-snapshot',type=Path)
    args=parser.parse_args(argv)
    if args.apply and (args.confirm!='append-current-mops-statements' or args.db_path is None): parser.error('apply需要DB及明確確認token')
    from scripts.scheduled.data_freshness_probe import _expected_latest_statement_period, _expected_latest_monthly_period
    from zoneinfo import ZoneInfo
    today=datetime.now(ZoneInfo('Asia/Taipei')).date()
    if args.period is None: args.period=_expected_latest_statement_period(today)
    parent=None
    if args.parent_weekly_root is not None:
        from data_module.scheduled_research_acquisition_binding import _path_matches_relocated
        parent=verify_weekly_acquisition(args.parent_weekly_root,now=datetime.now(timezone.utc),repository_root=ROOT)
        if parent.get('status') not in {'verified','partial'} or parent.get('core_exit_code')!=0: raise ValueError('weekly父收據未驗證，不能啟動現況更新')
        parent_receipt=read_bound_json(Path(parent['receipt_path']),expected_sha256=parent['receipt_sha256'])
        if args.db_path is None or not _path_matches_relocated(parent_receipt.payload['source_db_path'],args.db_path.resolve()):
            raise ValueError('現況更新DB與weekly父來源身分不符')
    year,quarter=map(int,args.period.split('-Q'))
    root=args.output_root/('current-mops-statements-'+uuid4().hex);root.mkdir(parents=True,exist_ok=False)
    records=[];receipts=[];failed=False
    def publish(payload: Mapping[str, object]) -> None:
        if args.status_path is not None:
            args.status_path.parent.mkdir(parents=True,exist_ok=True)
            temporary=args.status_path.with_name(args.status_path.name+'.'+uuid4().hex+'.tmp')
            temporary.write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf8')
            os.replace(temporary,args.status_path)
    publish({'schema_version':'current-mops-statements-status.v1','status':'running','started_at':datetime.now(timezone.utc).isoformat(),'run_root':str(root),'parent_weekly_binding':parent,'formal_pit_eligible':False})
    saved_capture=read_bound_json(args.captured_run/'receipt.json') if args.captured_run else None
    if saved_capture is not None and (saved_capture.payload.get('schema_version')!='current-mops-statements-update.v1' or saved_capture.payload.get('period')!=args.period):
        raise ValueError('既有capture身分／期別不符')
    for market in ['twse','tpex']:
        for statement,(route,_,_) in STATEMENTS.items():
            params={'encodeURIComponent':'1','step':'1','firstin':'1','off':'1','isQuery':'Y','TYPEK':'sii' if market=='twse' else 'otc','year':str(year-1911),'season':f'{quarter:02d}'}
            url=f'https://mopsov.twse.com.tw/mops/web/ajax_{route}'
            receipt: dict[str, object] = {'requested_url':url,'params':params,'market':market,'statement':statement,'started_at':datetime.now(timezone.utc).isoformat(),'source_available_at':None}
            try:
                source_available_at: datetime | None = None
                if saved_capture is not None:
                    candidates=[r for r in saved_capture.payload['requests'] if r['market']==market and r['statement']==statement]
                    if len(candidates)!=1 or candidates[0].get('http_status')!=200 or candidates[0]['requested_url']!=url or candidates[0].get('final_url')!=url or candidates[0]['params']!=params:
                        raise ValueError('\u65e2\u6709capture\u7684HTTP\uff0frequest\u8eab\u5206\u4e0d\u7b26')
                    original=candidates[0]
                    original_path=args.captured_run/f'{market}_{statement}.html'
                    body=_read_stable_bytes(original_path,max_bytes=32*1024*1024)
                    if len(body)!=original['bytes'] or hashlib.sha256(body).hexdigest()!=original['sha256']:
                        raise ValueError('\u65e2\u6709raw hash\u4e0d\u7b26')
                    raw_path=root/f'{market}_{statement}.html';raw_path.write_bytes(body)
                    receipt.update(http_status=200,final_url=original['final_url'],bytes=len(body),sha256=original['sha256'],raw_file=str(raw_path),original_capture_receipt_sha256=saved_capture.sha256,original_started_at=original['started_at'],original_completed_at=original.get('completed_at'),http_request_performed=False)
                    captured_at=original.get('completed_at')
                    source_available_at=None
                    if captured_at:
                        source_available_at=datetime.fromisoformat(str(captured_at).replace('Z','+00:00'))
                        if source_available_at.tzinfo is None or source_available_at.utcoffset() is None:
                            raise ValueError('captured run completion timestamp lacks a timezone')
                else:
                    body,source_available_at=_fetch_statement_body(url,params,root,f'{market}_{statement}',receipt)
                observed=datetime.now(timezone.utc)
                receipt['source_available_at']=source_available_at.isoformat() if source_available_at is not None else None
                rows,summary=parse_current_statement_html(body.decode('utf8'),market=market,period=args.period,statement=statement,observed_at=observed,source_available_at=source_available_at)
                records.extend(rows);receipt.update(status='normalized',completed_at=observed.isoformat(),normalization=summary)
            except Exception as exc:
                receipt.update(status='failed',error_type=type(exc).__name__,reason=str(exc));failed=True
            receipts.append(receipt);print(json.dumps(receipt,ensure_ascii=True),flush=True)
    monthly=None
    if args.include_monthly:
        try:
            from data_module.monthly_revenue_snapshot_harvester import build_mops_monthly_revenue_snapshot,write_mops_snapshot_csv
            from data_module.current_monthly_revenue_materialization import plan_current_revenue
            month=_expected_latest_monthly_period(today)
            if args.monthly_snapshot is not None:
                monthly_path=args.monthly_snapshot
            else:
                monthly_root=root/'monthly';monthly_path=monthly_root/'snapshot.csv'
                # 季報連續六次請求後稍作節流並啟用有限重試，避免 MOPS 瞬間連線拒絕。
                time.sleep(1.5)
                capture=build_mops_monthly_revenue_snapshot(start_period=month,end_period=month,markets=('twse','tpex'),fetch_date=today,save_html_dir=monthly_root/'raw_html',sleep_seconds=1.5,fetch_retries=2)
                if capture.diagnostics or not capture.valid_candidate:
                    diag_details=[{'code':d.code,'market':d.market,'source_id':d.source_id,'stock_code':d.stock_code,'message':d.message} for d in capture.diagnostics]
                    raise ValueError(f"月營收抓取未完整: {json.dumps(diag_details,ensure_ascii=False)}")
                write_mops_snapshot_csv(monthly_path,capture.rows)
            plan=plan_current_revenue(monthly_path);records.extend(plan.records);monthly=plan.custody
            if monthly['periods']!=[month]: raise ValueError('月營收既有快照不是目前應檢查期別')
        except Exception as exc:
            failed=True;monthly={'status':'failed','reason':str(exc)}
    result={'schema_version':'current-mops-statements-update.v1','period':args.period,'requests':receipts,'monthly':monthly,'parent_weekly_binding':parent,'run_root':str(root),'normalized_rows':len(records),'stock_count':len({r['stock_code'] for r in records}),'status':'blocked' if failed else 'candidate_verified','historical_pit_eligible':False,'formal_statement_items_written':False,'issuer_denominator_complete':False}
    if args.apply and not failed:
        db=args.db_path
        if db is None or not db.is_file(): raise FileNotFoundError(db)
        backup=root/'before.sqlite'
        try:
            from data_module.current_monthly_revenue_materialization import current_revenue_capacity_preflight_error
            capacity_error=current_revenue_capacity_preflight_error(db,root)
            if capacity_error: raise ValueError(capacity_error)
            with sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True) as src,sqlite3.connect(backup) as dst:
                src.backup(dst)
                if dst.execute('PRAGMA quick_check').fetchone()[0]!='ok': raise ValueError('備份quick_check失敗')
            with sqlite3.connect(db) as conn:
                conn.execute('BEGIN IMMEDIATE');inserted=insert_observations(conn,records);conn.commit()
            with sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True) as conn:
                for row in records:
                    actual=conn.execute('SELECT value,unit,source,market,source_available_at FROM fundamental_current_observations WHERE stock_code=? AND kind=? AND period=? AND item_code=? AND source_version=?',(row['stock_code'],row['kind'],row['period'],row['item_code'],row['source_version'])).fetchone()
                    expected=(row['value'],row['unit'],row['source'],row['market'],row.get('source_available_at') or None)
                    if actual is None or tuple(actual)!=expected:
                        raise ValueError(f"現況資料讀回不符：{row['stock_code']}/{row['item_code']}")
            result.update(status='applied',inserted_count=inserted,backup_file=str(backup),database=str(db),readback_verified=True)
            try:
                result['backup_retention']=_prune_old_mops_statement_backups(args.output_root,retain_latest=DEFAULT_RETAIN_MOPS_BACKUPS,protected_dirs=(root,))
            except Exception as exc:
                result['backup_retention']={'pruned_count':0,'error_type':type(exc).__name__,'error':str(exc)}
        except Exception as exc:
            failed=True
            result.update(status='apply_failed',error_type=type(exc).__name__,reason=str(exc),backup_file=str(backup))
    (root/'normalized_rows.json').write_text(json.dumps(records,ensure_ascii=False),encoding='utf8')
    result['normalized_artifact_sha256']=hashlib.sha256((root/'normalized_rows.json').read_bytes()).hexdigest()
    (root/'receipt.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    publish({'schema_version':'current-mops-statements-status.v1','status':result['status'],'completed_at':datetime.now(timezone.utc).isoformat(),'run_root':str(root),'receipt_path':str(root/'receipt.json'),'receipt_sha256':hashlib.sha256((root/'receipt.json').read_bytes()).hexdigest(),'normalized_rows':len(records),'formal_pit_eligible':False})
    print(json.dumps(result,ensure_ascii=True,indent=2))
    return 2 if failed else 0


if __name__=='__main__':raise SystemExit(main())
