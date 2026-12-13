# -*- coding: utf-8 -*-
import base64

from odoo.exceptions import ValidationError

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding


def load_private_key(pem):
    if not pem:
        raise ValidationError('渠道未配置应用私钥（PEM）。')
    try:
        return serialization.load_pem_private_key(pem.encode('utf-8'), password=None)
    except Exception:
        raise ValidationError('应用私钥格式不正确，需要 PKCS#8 PEM（-----BEGIN PRIVATE KEY-----）。')


def load_public_key(pem):
    if not pem:
        raise ValidationError('渠道未配置平台公钥（PEM）。')
    try:
        return serialization.load_pem_public_key(pem.encode('utf-8'))
    except Exception:
        raise ValidationError('平台公钥格式不正确，需要 -----BEGIN PUBLIC KEY----- 的 PEM。')


def rsa2_sign(text, private_key_pem):
    key = load_private_key(private_key_pem)
    signature = key.sign(text.encode('utf-8'), padding.PKCS1v15(), hashes.SHA256())
    return base64.b64encode(signature).decode('utf-8')


def rsa2_verify(text, signature_b64, public_key_pem):
    key = load_public_key(public_key_pem)
    try:
        key.verify(base64.b64decode(signature_b64), text.encode('utf-8'),
                   padding.PKCS1v15(), hashes.SHA256())
        return True
    except Exception:
        return False
