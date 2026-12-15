"""Send qualified training rows to an already-authorized private Colab session."""
import json
import re

from ml_module.research_coverage_upload import upload_qualified_training_rows
from scripts.research.run_colab_incremental import invoke
from scripts.research.run_v27_trees import transfer


def upload_to_session(session: str, connection, candidates, records, **kwargs):
    """The caller owns session/budget and proves data transmission authorization."""
    if not re.fullmatch(r'baldr-[a-z0-9-]{1,60}', session):
        raise ValueError('invalid owned session')
    if 'upload' in kwargs:
        raise ValueError('upload callback is fixed')
    def send(payload, digest):
        transfer(session, digest, payload)
        code = ("import hashlib,json,pathlib\n"
                f"p=pathlib.Path('/content/{digest}')\n"
                "print('BALDR_QUALIFIED='+json.dumps({'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}))\n")
        out = invoke(['exec', '--session', session, '--timeout', '60'], code.encode(), 75)
        matches = re.findall(r'BALDR_QUALIFIED=(\{[^\n]+\})', out)
        if len(matches) != 1:
            raise ValueError('missing remote receipt')
        return json.loads(matches[0]).get('sha256')
    return upload_qualified_training_rows(connection, candidates, records, upload=send, **kwargs)
