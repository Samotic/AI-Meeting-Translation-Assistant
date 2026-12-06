from fastapi import Request

def sessions(request: Request): return request.app.state.sessions
def pipeline(request: Request): return request.app.state.pipeline
def storage(request: Request): return request.app.state.storage
