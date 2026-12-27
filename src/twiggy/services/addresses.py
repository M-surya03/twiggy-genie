from sqlalchemy import select
from sqlalchemy.orm import Session

from twiggy.models import User, UserAddress
from twiggy.services.errors import ServiceError


def _lock_user(db: Session, user_id: int) -> User:
    user = db.scalar(select(User).where(User.id == user_id).with_for_update())
    if user is None:
        raise ServiceError("user_not_found", "User not found.", 404)
    return user


def list_user_addresses(db: Session, user_id: int) -> list[UserAddress]:
    return list(
        db.scalars(
            select(UserAddress)
            .where(UserAddress.user_id == user_id)
            .order_by(UserAddress.id)
        ).all()
    )


def create_user_address(
    db: Session,
    user: User,
    *,
    label: str,
    address: str,
    is_default: bool = False,
) -> UserAddress:
    profile = _lock_user(db, user.id)
    existing = db.scalars(
        select(UserAddress)
        .where(UserAddress.user_id == user.id)
        .order_by(UserAddress.id)
        .with_for_update()
    ).all()
    make_default = is_default or not existing
    if make_default:
        for saved in existing:
            saved.is_default = False
        db.flush()

    saved_address = UserAddress(
        user_id=user.id,
        label=label.strip(),
        address=address.strip(),
        is_default=make_default,
    )
    db.add(saved_address)
    if make_default:
        profile.address = saved_address.address
    db.commit()
    db.refresh(saved_address)
    return saved_address


def set_default_user_address(
    db: Session,
    user: User,
    address_id: int,
) -> UserAddress:
    profile = _lock_user(db, user.id)
    saved_addresses = db.scalars(
        select(UserAddress)
        .where(UserAddress.user_id == user.id)
        .order_by(UserAddress.id)
        .with_for_update()
    ).all()
    selected = next(
        (saved for saved in saved_addresses if saved.id == address_id),
        None,
    )
    if selected is None:
        raise ServiceError("address_not_found", "Saved address not found.", 404)

    for saved in saved_addresses:
        saved.is_default = False
    db.flush()
    selected.is_default = True
    profile.address = selected.address
    db.commit()
    db.refresh(selected)
    return selected


def delete_user_address(db: Session, user: User, address_id: int) -> None:
    profile = _lock_user(db, user.id)
    saved_addresses = db.scalars(
        select(UserAddress)
        .where(UserAddress.user_id == user.id)
        .order_by(UserAddress.id)
        .with_for_update()
    ).all()
    selected = next(
        (saved for saved in saved_addresses if saved.id == address_id),
        None,
    )
    if selected is None:
        raise ServiceError("address_not_found", "Saved address not found.", 404)

    was_default = selected.is_default
    db.delete(selected)
    if was_default:
        db.flush()
        replacement = next(
            (saved for saved in saved_addresses if saved.id != address_id),
            None,
        )
        if replacement is None:
            profile.address = None
        else:
            replacement.is_default = True
            profile.address = replacement.address
    db.commit()


def sync_profile_address(db: Session, user: User, address: str | None) -> None:
    profile = _lock_user(db, user.id)
    saved_addresses = db.scalars(
        select(UserAddress)
        .where(UserAddress.user_id == user.id)
        .order_by(UserAddress.id)
        .with_for_update()
    ).all()
    default_address = next(
        (saved for saved in saved_addresses if saved.is_default),
        None,
    )

    if address is None or not address.strip():
        if default_address is None:
            profile.address = None
            return
        db.delete(default_address)
        db.flush()
        replacement = next(
            (saved for saved in saved_addresses if saved.id != default_address.id),
            None,
        )
        if replacement is None:
            profile.address = None
        else:
            replacement.is_default = True
            profile.address = replacement.address
        return

    normalized = address.strip()
    matching = next(
        (saved for saved in saved_addresses if saved.address == normalized),
        None,
    )
    if matching is not None:
        for saved in saved_addresses:
            saved.is_default = False
        db.flush()
        matching.is_default = True
        profile.address = matching.address
    elif default_address is not None:
        default_address.address = normalized
        default_address.is_default = True
        profile.address = normalized
    else:
        db.add(
            UserAddress(
                user_id=user.id,
                label="Default",
                address=normalized,
                is_default=True,
            )
        )
        profile.address = normalized
