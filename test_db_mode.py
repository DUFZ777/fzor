"""Run with python3 -B test_db_mode.py on Linux, from the extracted source tree."""
import os,sys,stat,subprocess,tempfile,unittest
from pathlib import Path
@unittest.skipUnless(sys.platform.startswith('linux'),'Linux installer')
class DBMode(unittest.TestCase):
    def test_creation(self):
        src=Path('first-node.sh').read_text().split("<<'PYDB'\n")[1].split('\nPYDB')[0]
        with tempfile.TemporaryDirectory() as d:
            db=Path(d)/'compute.db'
            cmd=[sys.executable,'-I','-B','-c','import os;os.umask(0o022)\n'+src,str(db)]
            subprocess.run(cmd,check=True)
            subprocess.run([sys.executable,'-B','coordinator.py','--data',d,'init'],check=True,stdout=subprocess.DEVNULL)
            self.assertEqual(stat.S_IMODE(db.stat().st_mode),0o600)
            before=db.read_bytes()
            self.assertNotEqual(subprocess.run(cmd,stderr=subprocess.DEVNULL).returncode,0)
            self.assertEqual(before,db.read_bytes())
if __name__=='__main__':unittest.main()
