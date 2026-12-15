"""Generate a macOS service file only; never load it or enable a listener."""
import argparse, os, plistlib, shutil
from pathlib import Path

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--node', default=shutil.which('node'))
    parser.add_argument('--output', type=Path, required=True)
    args=parser.parse_args()
    if not args.node or not Path(args.node).is_file(): parser.error('Provide an existing Node 22.13+ executable with --node')
    root=Path(__file__).resolve().parents[1]
    state=root/'.bridge-state'
    state.mkdir(exist_ok=True,mode=0o700)
    plist={'Label':'com.truepoint.kidde-support-webhook','ProgramArguments':[str(Path(args.node).resolve()),str(root/'bridge/listener.mjs')],'WorkingDirectory':str(root),'RunAtLoad':True,'KeepAlive':True,'ThrottleInterval':15,'StandardOutPath':str(state/'listener.log'),'StandardErrorPath':str(state/'listener.stderr'),'EnvironmentVariables':{'PATH':os.environ.get('PATH','/usr/bin:/bin'),'HOME':str(Path.home())}}
    args.output.write_bytes(plistlib.dumps(plist))
    print('Service file generated; it has not been installed or started.')
if __name__=='__main__': main()
