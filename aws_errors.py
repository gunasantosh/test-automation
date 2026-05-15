"""
Detect AWS credential / session errors from Strands + Bedrock (boto3) chains.
"""

from __future__ import annotations

def is_aws_credential_or_token_error(exc: BaseException) -> bool:
    """True when failure is due to missing, invalid, or expired AWS credentials."""
    msg = str(exc).lower()
    needles = (
        "expiredtoken",
        "expired token",
        "security token included in the request is expired",
        "invalidaccesskeyid",
        "invalidclienttokenid",
        "credentials could not be loaded",
        "unable to locate credentials",
        "unrecognizedclientexception",
        "access denied",
    )
    if any(n in msg for n in needles):
        return True

    cur: BaseException | None = exc
    while cur is not None:
        try:
            from botocore.exceptions import ClientError, NoCredentialsError, PartialCredentialsError

            if isinstance(cur, (NoCredentialsError, PartialCredentialsError)):
                return True
            if isinstance(cur, ClientError):
                code = (cur.response or {}).get("Error", {}).get("Code", "") or ""
                if code in (
                    "ExpiredTokenException",
                    "ExpiredToken",
                    "InvalidClientTokenId",
                    "UnrecognizedClientException",
                    "InvalidAccessKeyId",
                    "AccessDenied",
                ):
                    return True
        except Exception:
            pass
        cur = cur.__cause__ or cur.__context__
    return False


def credential_error_user_hint() -> str:
    return (
        "AWS credentials for Bedrock appear missing or expired. "
        "Refresh them (e.g. `aws sso login` or new IAM keys), ensure "
        "`AWS_PROFILE` / `AWS_REGION` are correct, then run the suite again. "
        "The server now builds a fresh Bedrock client each run so a login "
        "refresh is picked up without restarting uvicorn."
    )


def augment_error_message(exc: BaseException) -> str:
    base = str(exc)
    if is_aws_credential_or_token_error(exc):
        return f"{base} — {credential_error_user_hint()}"
    return base
