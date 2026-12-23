"""Child process: JSON string per stdin line -> JSON object per stdout line. Only pip packages: jdk4py (JRE), py2opsin (jar), jpype1 (bridge)."""
import importlib.util, json, sys
from pathlib import Path
import jdk4py, jpype
def main() -> None:
    jar = next(Path(importlib.util.find_spec("py2opsin").submodule_search_locations[0]).glob("opsin-cli-*.jar"))  # find_spec: do not import py2opsin, it spawns `java -version`
    lib = next(jdk4py.JAVA_HOME.rglob("libjvm.*"))
    jpype.startJVM(str(lib), "-Xmx128m", "-XX:+UseSerialGC", "-XX:TieredStopAtLevel=1", "-XX:+ExitOnOutOfMemoryError", classpath=[str(jar)], convertStrings=True)
    N = jpype.JClass("uk.ac.cam.ch.wwmm.opsin.NameToStructure").getInstance()
    out = sys.stdout; out.write('{"ready":true}\n'); out.flush()
    for line in sys.stdin:
        r = N.parseChemicalName(json.loads(line))
        out.write(json.dumps({"status": str(r.getStatus()), "smiles": r.getSmiles(), "message": r.getMessage(), "warnings": [[str(w.getType()), w.getMessage()] for w in r.getWarnings()]}) + "\n"); out.flush()
main()
