import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("K_ANTET_ANIMASYON", "0")        # ekran görüntüsü/yerleşim testleri kararlı kalsın
# testler kullanıcının gerçek ayarlarına (kayıt defteri, %APPDATA%\AntetKontrol) yazmaz
import tempfile  # noqa: E402
os.environ["K_ANTET_AYAR_DIZINI"] = tempfile.mkdtemp(prefix="k_antet_test_ayar_")

import pytest  # noqa: E402

from antet.audit import Auditor  # noqa: E402
from antet.catalog import load_catalog  # noqa: E402


@pytest.fixture(scope="session")
def catalog():
    return load_catalog()


@pytest.fixture(scope="session")
def auditor(catalog):
    return Auditor(catalog)


@pytest.fixture(scope="session")
def work(tmp_path_factory):
    return tmp_path_factory.mktemp("antet")


def audit_one(auditor, path):
    run = auditor.audit_paths([str(path)])
    assert len(run.docs) == 1, [d.doc_key for d in run.docs]
    return run.docs[0]


def errors(doc, rule=None, field=None):
    return [f for f in doc.errors if (rule is None or f.rule_id == rule) and (field is None or f.field_key == field)]


def verifs(doc, rule=None, field=None):
    return [f for f in doc.verifications if (rule is None or f.rule_id == rule) and (field is None or f.field_key == field)]
