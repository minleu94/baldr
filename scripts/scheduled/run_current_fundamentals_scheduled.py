"""既有weekly之後的現況更新：單一writer、有界child、獨立終端證據。"""
from __future__ import annotations
import argparse
from datetime import datetime,timedelta,timezone
import hashlib,json,os,sqlite3,subprocess,sys
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))


def retry_required(status_path: Path, db: Path, now: datetime) -> tuple[bool,str]:
    """成功收據、六市場原件與 SQLite 現況期別同時可讀回才略過補試。"""
    from scripts.scheduled.data_freshness_probe import _expected_latest_statement_period
    expected=_expected_latest_statement_period(now.astimezone(ZoneInfo('Asia/Taipei')).date())
    try:
        status=json.loads(status_path.read_bytes())
        if status.get('status')!='applied': return True,'previous_child_not_applied'
        completed=datetime.fromisoformat(status['completed_at'])
        if completed.tzinfo is None or completed>now or now-completed>timedelta(days=7):
            return True,'previous_child_not_recent'
        receipt_path=Path(status['receipt_path'])
        raw=receipt_path.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=status['receipt_sha256']:
            return True,'receipt_hash_mismatch'
        receipt=json.loads(raw)
        if receipt.get('period')!=expected or receipt.get('status')!='applied':
            return True,'expected_quarter_missing'
        requests=receipt['requests']
        actual_keys={(item['market'],item['statement']) for item in requests}
        from data_module.mops_current_statement_html import STATEMENTS
        expected_keys={(market,statement) for market in ('twse','tpex') for statement in STATEMENTS}
        if actual_keys!=expected_keys or len(requests)!=len(expected_keys):
            return True,'statement_source_scope_incomplete'
        for item in requests:
            raw_path=Path(item['raw_file'])
            if item.get('status')!='normalized' or hashlib.sha256(raw_path.read_bytes()).hexdigest()!=item['sha256']:
                return True,'statement_source_missing_or_changed'
        with sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True) as conn:
            for item in requests:
                count=conn.execute("SELECT COUNT(*) FROM fundamental_current_observations WHERE kind='statement_item' AND period=? AND market=? AND source_version=?", (expected,item['market'],item['normalization']['source_version'])).fetchone()[0]
                if count!=item['normalization']['row_count']:
                    return True,'statement_sqlite_readback_incomplete'
        return False,'current_quarter_sources_and_sqlite_verified'
    except (OSError,ValueError,KeyError,TypeError,sqlite3.Error):
        return True,'previous_evidence_unavailable'


def main(argv:list[str]|None=None)->int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-root',required=True,type=Path)
    parser.add_argument('--db-path',required=True,type=Path)
    parser.add_argument('--retry-if-needed',action='store_true',help='獨立自然補試；只補現況來源，不授予正式歷史 PIT')
    args=parser.parse_args(argv)
    root=args.output_root/'scheduled/current_fundamentals';root.mkdir(parents=True,exist_ok=True)
    status=root/'latest_status.json'
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    lock=(root/'writer.lock').open('a+b')
    acquired=False
    try:
        if os.name=='nt':
            import msvcrt
            lock.seek(0);lock.write(b'0');lock.flush();lock.seek(0)
            try: msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1);acquired=True
            except OSError:
                print('已有現況更新writer，拒絕重複執行');return 2
        retry_reason=None
        if args.retry_if_needed:
            due,retry_reason=retry_required(status,args.db_path,datetime.now(timezone.utc))
            if not due:
                terminal={'schema_version':'scheduled-current-fundamentals-terminal.v1','completed_at':datetime.now(timezone.utc).isoformat(),'status':'no_retry_due','exit_code':0,'reason':retry_reason,'formal_pit_eligible':False}
                (root/(stamp+'.terminal.json')).write_text(json.dumps(terminal,ensure_ascii=False,indent=2),encoding='utf8')
                print(json.dumps(terminal,ensure_ascii=True));return 0
        command=[sys.executable,str(ROOT/'scripts/update_current_mops_statements.py'),'--output-root',str(args.output_root),'--db-path',str(args.db_path),'--status-path',str(status),'--apply','--confirm','append-current-mops-statements']
        if not args.retry_if_needed:
            command.extend(['--parent-weekly-root',str(args.output_root),'--include-monthly'])
        log=root/(stamp+'.log')
        with log.open('wb') as stream:
            try:
                result=subprocess.run(command,cwd=ROOT,stdout=stream,stderr=subprocess.STDOUT,timeout=600,check=False)
                exit_code=result.returncode;outcome='completed' if exit_code==0 else 'failed'
            except subprocess.TimeoutExpired:
                exit_code=124;outcome='timeout_outcome_requires_readback'
        terminal={'schema_version':'scheduled-current-fundamentals-terminal.v1','completed_at':datetime.now(timezone.utc).isoformat(),'exit_code':exit_code,'status':outcome,'log_path':str(log),'child_status_path':str(status),'formal_pit_eligible':False,'natural_trigger_verified':False,'retry_reason':retry_reason}
        (root/(stamp+'.terminal.json')).write_text(json.dumps(terminal,ensure_ascii=False,indent=2),encoding='utf8')
        print(json.dumps(terminal,ensure_ascii=True))
        return exit_code
    finally:
        if acquired:
            lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)
        lock.close()


if __name__=='__main__':raise SystemExit(main())
