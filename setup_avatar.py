import io,tarfile,urllib.request
from pathlib import Path
root=Path(__file__).resolve().parent/'avatar_web/vendor'
for name,url,keep in [
 ('three','https://registry.npmjs.org/three/-/three-0.180.0.tgz',('build/','examples/jsm/','LICENSE')),
 ('three-vrm-animation','https://registry.npmjs.org/@pixiv/three-vrm-animation/-/three-vrm-animation-3.5.5.tgz',('lib/','LICENSE')),
 ('three-vrm','https://registry.npmjs.org/@pixiv/three-vrm/-/three-vrm-3.5.5.tgz',('lib/','LICENSE'))]:
    data=urllib.request.urlopen(url,timeout=60).read()
    with tarfile.open(fileobj=io.BytesIO(data),mode='r:gz') as archive:
        for member in archive.getmembers():
            path=member.name.removeprefix('package/')
            if member.isfile() and any(path.startswith(prefix) for prefix in keep):
                target=(root/name/path).resolve()
                if not target.is_relative_to((root/name).resolve()): raise ValueError(path)
                target.parent.mkdir(parents=True,exist_ok=True)
                target.write_bytes(archive.extractfile(member).read())
    print(name,'downloaded')
