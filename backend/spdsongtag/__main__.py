import os
import uvicorn

# One Uvicorn process; persistent worker obtains a lock in /data.
if __name__=="__main__":
    os.umask(0o077)
    uvicorn.run("spdsongtag.api:create_app",factory=True,host=os.environ.get("SPDTAG_HOST","0.0.0.0"),port=int(os.environ.get("SPDTAG_PORT","8080")),workers=1)
