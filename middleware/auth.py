from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
import jwt
from typing import List

class BearerAuthMiddleware(BaseHTTPMiddleware):
    """Bearer token authentication middleware"""
    
    def __init__(
        self, 
        app, 
        secret_key: str, 
        algorithm: str = "HS256"
    ):
        super().__init__(app)
        self.secret_key = secret_key
        self.algorithm = algorithm
    
    async def dispatch(self, request: Request, call_next):
        """Process the request and verify Bearer token"""
        
        # Get Authorization header
        auth_header = request.headers.get("Authorization")
        
        if not auth_header:
            return JSONResponse(
                status_code=401,
                content={"detail": "Authorization header missing"},
                headers={"WWW-Authenticate": "Bearer"},
            )
        
        # Check Bearer format
        try:
            scheme, token = auth_header.split()
            if scheme.lower() != "bearer":
                raise ValueError("Invalid authentication scheme")
        except ValueError:
            return JSONResponse(
                status_code=401,
                content={"detail": "Invalid Authorization header format"},
                headers={"WWW-Authenticate": "Bearer"},
            )
        
        # Verify token
        try:
            payload = jwt.decode(token, self.secret_key, algorithms=[self.algorithm])
            
            # Add user info to request state
            request.state.user = payload
            request.state.user_id = payload.get("sub")

            # additional check if needed
            if not request.state.user_id:
                return JSONResponse(
                    status_code=401,
                    content={"detail": "User ID not found in token"},
                    headers={"WWW-Authenticate": "Bearer"},
                )
            
        except jwt.ExpiredSignatureError:
            return JSONResponse(
                status_code=401,
                content={"detail": "Token has expired"},
                headers={"WWW-Authenticate": "Bearer"},
            )
        except jwt.InvalidTokenError:
            return JSONResponse(
                status_code=401,
                content={"detail": "Invalid token"},
                headers={"WWW-Authenticate": "Bearer"},
            )
        
        # Continue to endpoint
        response = await call_next(request)
        return response
