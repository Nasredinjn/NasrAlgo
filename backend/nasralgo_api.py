"""PyInstaller entry point for the private NasrAlgo API sidecar."""
import os
import uvicorn
from main import app

if __name__ == '__main__':
    uvicorn.run(app, host='127.0.0.1', port=int(os.environ.get('NASRALGO_API_PORT', '8000')), log_level='warning')
