"""设置页：API Key / 模型厂商，含连通性测试。

明文密钥只存本地数据库，读取接口一律返回脱敏值；用户不填新 Key 时保留旧值。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Setting
from app.schemas import MessageOut, SettingsIn, SettingsOut, TestConnectionIn
from app.services import llm
from app.services.summarizer import get_setting, mask_key

router = APIRouter(prefix="/api/settings", tags=["settings"])


def _bulk_set(db: Session, values: dict[str, str]) -> None:
    for key, value in values.items():
        row = db.get(Setting, key)
        if row is None:
            db.add(Setting(key=key, value=value))
        else:
            row.value = value
    db.commit()


def _current(db: Session) -> SettingsOut:
    key = get_setting(db, "llm.api_key")
    return SettingsOut(
        provider=get_setting(db, "llm.provider") or "openai",
        api_key_masked=mask_key(key),
        api_key_set=bool(key),
        base_url=get_setting(db, "llm.base_url"),
        model=get_setting(db, "llm.model"),
        providers=llm.provider_meta_list(),
    )


@router.get("", response_model=SettingsOut)
def get_settings(db: Session = Depends(get_db)):
    return _current(db)


@router.put("", response_model=SettingsOut)
def save_settings(payload: SettingsIn, db: Session = Depends(get_db)):
    provider = payload.provider.strip().lower()
    if provider not in llm.PROVIDERS:
        raise HTTPException(400, f"不支持的模型厂商：{provider}")

    values = {
        "llm.provider": provider,
        "llm.base_url": (payload.base_url or "").strip(),
        "llm.model": (payload.model or "").strip(),
    }
    # 空值、脱敏占位值一律视为「不修改」，避免把已保存的 Key 覆盖掉
    new_key = (payload.api_key or "").strip()
    if payload.clear_api_key:
        values["llm.api_key"] = ""
    elif new_key and "****" not in new_key:
        values["llm.api_key"] = new_key
    _bulk_set(db, values)
    return _current(db)


@router.post("/test", response_model=MessageOut)
def test_connection(payload: TestConnectionIn, db: Session = Depends(get_db)):
    provider = payload.provider or get_setting(db, "llm.provider")
    api_key = (payload.api_key or "").strip() or get_setting(db, "llm.api_key")
    base_url = payload.base_url if payload.base_url is not None else get_setting(db, "llm.base_url")
    model = payload.model if payload.model is not None else get_setting(db, "llm.model")
    try:
        reply = llm.test_connection(provider, api_key, base_url, model)
        return MessageOut(ok=True, message="连接成功", data={"reply": reply})
    except llm.LLMError as exc:
        return MessageOut(ok=False, message=str(exc)[:220])
