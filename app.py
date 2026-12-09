from __future__ import annotations

from typing import Any

import pymysql
import streamlit as st

from db import (
    DBConfigError,
    create_restaurant,
    delete_restaurant,
    ensure_database_initialized,
    get_categories,
    get_restaurant_detail_with_reviews,
    search_restaurants,
    update_restaurant,
    validate_restaurant_data,
)

st.set_page_config(
    page_title="제주 맛집 관리 시스템",
    page_icon="🍊",
    layout="wide",
)


def _format_stars(rating: int) -> str:
    filled = max(0, min(5, int(rating)))
    return "★" * filled + "☆" * (5 - filled)


def _init_database_once() -> None:
    if st.session_state.get("db_initialized"):
        return
    created_now = ensure_database_initialized()
    st.session_state["db_initialized"] = True
    if created_now:
        st.session_state["just_initialized"] = True


def main() -> None:
    st.title("🍊 제주 맛집 관리 시스템")
    st.caption("TiDB Cloud(MySQL 호환) 연동 · 제3정규형(3NF) 기반 맛집 및 리뷰 관리 웹앱")

    try:
        _init_database_once()
    except DBConfigError as exc:
        st.error(f"데이터베이스 설정 오류: {exc}")
        st.info(
            "프로젝트 루트의 `secrets.toml.example` 파일을 `.streamlit/secrets.toml`로 복사한 뒤 "
            "TiDB Cloud 접속 정보를 입력하고 앱을 다시 실행해 주세요."
        )
        st.stop()
    except pymysql.Error as exc:
        st.error(f"TiDB Cloud 데이터베이스 연결 또는 초기화에 실패했습니다: {exc}")
        st.info(
            "`.streamlit/secrets.toml`의 호스트, 포트(기본 4000), 사용자, 비밀번호, 데이터베이스명과 "
            "TiDB Cloud 네트워크/IP 허용 설정을 확인해 주세요."
        )
        st.stop()

    if st.session_state.pop("just_initialized", False):
        st.toast("초기 테이블 생성 및 제주 맛집 샘플 데이터 적재를 완료했습니다.", icon="✅")

    try:
        categories = get_categories()
        all_restaurants = search_restaurants(keyword="", category_id=None, sort_by="latest")
    except pymysql.Error as exc:
        st.error(f"데이터를 불러오는 중 오류가 발생했습니다: {exc}")
        st.stop()

    total_restaurants = len(all_restaurants)
    total_reviews = sum(int(r["review_count"]) for r in all_restaurants)
    rated_restaurants = [r for r in all_restaurants if r["avg_rating"] is not None]
    if total_reviews > 0 and rated_restaurants:
        weighted_sum = sum(
            float(r["avg_rating"]) * int(r["review_count"]) for r in rated_restaurants
        )
        overall_avg = f"{weighted_sum / total_reviews:.1f}점"
    else:
        overall_avg = "-"

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("등록 맛집 수", f"{total_restaurants}곳")
    col2.metric("카테고리 수", f"{len(categories)}개")
    col3.metric("전체 리뷰 수", f"{total_reviews}건")
    col4.metric("전체 평균 평점", overall_avg)

    st.divider()

    tab_search, tab_create, tab_edit, tab_delete = st.tabs(
        ["🔍 맛집 검색 · 상세", "➕ 맛집 등록", "✏️ 맛집 수정", "🗑️ 맛집 삭제"]
    )

    with tab_search:
        _render_search_and_detail_tab(categories)

    with tab_create:
        _render_create_tab(categories)

    with tab_edit:
        _render_edit_tab(categories, all_restaurants)

    with tab_delete:
        _render_delete_tab(all_restaurants)


def _render_search_and_detail_tab(categories: list[dict[str, Any]]) -> None:
    st.subheader("맛집 검색 및 목록 조회")

    filter_col1, filter_col2, filter_col3 = st.columns([2, 1.2, 1])
    with filter_col1:
        keyword = st.text_input(
            "키워드 검색",
            placeholder="상호명, 주소, 대표 메뉴, 소개 내용으로 검색하세요",
        )
    with filter_col2:
        category_options: list[tuple[int | None, str]] = [(None, "전체 카테고리")] + [
            (int(cat["id"]), str(cat["name"])) for cat in categories
        ]
        selected_cat = st.selectbox(
            "카테고리 선택",
            options=category_options,
            format_func=lambda item: item[1],
        )
        selected_category_id = selected_cat[0]
    with filter_col3:
        sort_options = [
            ("latest", "최신 등록순"),
            ("rating", "평점 높은순"),
            ("reviews", "리뷰 많은순"),
            ("name", "상호명 가나다순"),
        ]
        selected_sort = st.selectbox(
            "정렬 기준",
            options=sort_options,
            format_func=lambda item: item[1],
        )[0]

    results = search_restaurants(
        keyword=keyword,
        category_id=selected_category_id,
        sort_by=selected_sort,
    )

    st.write(f"검색 결과: 총 **{len(results)}곳**")

    if not results:
        st.info("조건에 맞는 맛집이 없습니다. 검색어나 카테고리 필터를 변경해 보세요.")
        return

    table_rows = [
        {
            "ID": int(row["id"]),
            "카테고리": row["category_name"],
            "상호명": row["name"],
            "대표 메뉴": row["signature_menu"] or "-",
            "주소": row["address"],
            "평균 평점": f"{float(row['avg_rating']):.1f} / 5.0"
            if row["avg_rating"] is not None
            else "평점 없음",
            "리뷰 수": f"{int(row['review_count'])}건",
        }
        for row in results
    ]
    st.dataframe(table_rows, use_container_width=True, hide_index=True)

    st.divider()
    st.subheader("맛집 상세 정보 및 연결 리뷰")

    selected_item = st.selectbox(
        "상세 정보를 확인할 맛집을 선택하세요",
        options=results,
        format_func=lambda row: f"[{row['category_name']}] {row['name']} ({row['address']})",
        key="detail_restaurant_select",
    )

    if selected_item is None:
        return

    restaurant, reviews = get_restaurant_detail_with_reviews(int(selected_item["id"]))
    if restaurant is None:
        st.warning("선택한 맛집 정보를 찾을 수 없습니다. 목록을 새로고침해 주세요.")
        return

    with st.container(border=True):
        header_col, stat_col = st.columns([3, 1])
        with header_col:
            st.markdown(f"### {restaurant['name']}")
            st.caption(
                f"카테고리: **{restaurant['category_name']}** | {restaurant['category_description'] or ''}"
            )
        with stat_col:
            if reviews:
                avg_score = sum(int(rv["rating"]) for rv in reviews) / len(reviews)
                st.metric("평균 평점", f"{avg_score:.1f}점", f"리뷰 {len(reviews)}건")
            else:
                st.metric("평균 평점", "-", "리뷰 0건")

        info_col1, info_col2 = st.columns(2)
        with info_col1:
            st.markdown(f"- **주소**: {restaurant['address']}")
            st.markdown(f"- **전화번호**: {restaurant['phone'] or '등록된 연락처 없음'}")
        with info_col2:
            st.markdown(
                f"- **대표 메뉴**: {restaurant['signature_menu'] or '등록된 대표 메뉴 없음'}"
            )
            st.markdown(
                f"- **영업 시간**: {restaurant['opening_hours'] or '등록된 영업 시간 없음'}"
            )

        if restaurant["description"]:
            st.markdown(f"**상세 소개**\n\n{restaurant['description']}")

    st.markdown(f"#### 💬 연결된 리뷰 ({len(reviews)}건)")
    if not reviews:
        st.info("이 맛집에는 아직 등록된 리뷰가 없습니다.")
    else:
        for rv in reviews:
            stars = _format_stars(int(rv["rating"]))
            visited_text = (
                rv["visited_at"].strftime("%Y-%m-%d")
                if rv["visited_at"] is not None
                else "방문일 미기재"
            )
            with st.container(border=True):
                top_left, top_right = st.columns([3, 1])
                with top_left:
                    st.markdown(
                        f"**{rv['author_name']}** · {stars} ({rv['rating']}점)"
                    )
                with top_right:
                    st.caption(f"방문일: {visited_text}")
                st.write(rv["content"])


def _render_create_tab(categories: list[dict[str, Any]]) -> None:
    st.subheader("새 제주 맛집 등록")
    st.caption("`*` 표시된 항목은 필수 입력 사항입니다.")

    if "create_done_msg" in st.session_state:
        st.success(st.session_state.pop("create_done_msg"))

    if not categories:
        st.warning("등록된 카테고리가 없어 맛집을 추가할 수 없습니다.")
        return

    form_ver = int(st.session_state.get("create_form_ver", 0))
    with st.form(f"create_restaurant_form_{form_ver}", clear_on_submit=False):
        selected_cat = st.selectbox(
            "카테고리 *",
            options=categories,
            format_func=lambda cat: f"{cat['name']} - {cat['description'] or ''}",
        )
        name = st.text_input("상호명 *", max_chars=100, placeholder="예: 제주오름흑돼지")
        address = st.text_input(
            "주소 *",
            max_chars=255,
            placeholder="예: 제주특별자치도 제주시 연동 123-4",
        )
        col1, col2 = st.columns(2)
        with col1:
            phone = st.text_input(
                "전화번호",
                max_chars=20,
                placeholder="예: 064-742-1024",
            )
            signature_menu = st.text_input(
                "대표 메뉴",
                max_chars=100,
                placeholder="예: 흑돼지 근고기 600g",
            )
        with col2:
            opening_hours = st.text_input(
                "영업 시간",
                max_chars=100,
                placeholder="예: 11:30 - 22:00",
            )
        description = st.text_area(
            "상세 소개",
            max_chars=2000,
            placeholder="매장 분위기, 주차 여부, 추천 포인트 등을 입력해 주세요.",
        )

        submitted = st.form_submit_button("맛집 등록하기", type="primary")

    if submitted:
        category_id = int(selected_cat["id"]) if selected_cat else None
        errors = validate_restaurant_data(
            category_id=category_id,
            name=name,
            address=address,
            phone=phone,
            signature_menu=signature_menu,
            opening_hours=opening_hours,
            description=description,
        )
        if errors:
            for err in errors:
                st.error(err)
            return

        try:
            new_id = create_restaurant(
                category_id=int(category_id),  # type: ignore[arg-type]
                name=name,
                address=address,
                phone=phone,
                signature_menu=signature_menu,
                opening_hours=opening_hours,
                description=description,
            )
            st.session_state["create_form_ver"] = form_ver + 1
            st.session_state["create_done_msg"] = (
                f"맛집 `{name.strip()}`(ID: {new_id})이(가) 성공적으로 등록되었습니다."
            )
            st.rerun()
        except pymysql.Error as exc:
            st.error(f"맛집 등록 중 데이터베이스 오류가 발생했습니다: {exc}")


def _render_edit_tab(
    categories: list[dict[str, Any]],
    all_restaurants: list[dict[str, Any]],
) -> None:
    st.subheader("기존 맛집 정보 수정")

    if "update_done_msg" in st.session_state:
        st.success(st.session_state.pop("update_done_msg"))

    if not all_restaurants:
        st.info("수정할 수 있는 등록된 맛집이 없습니다.")
        return

    selected_row = st.selectbox(
        "수정할 맛집을 선택하세요",
        options=all_restaurants,
        format_func=lambda row: f"[ID {row['id']}] {row['name']} ({row['category_name']})",
        key="edit_restaurant_select",
    )
    if selected_row is None:
        return

    restaurant_id = int(selected_row["id"])
    category_ids = [int(cat["id"]) for cat in categories]
    current_cat_id = int(selected_row["category_id"])
    default_cat_index = (
        category_ids.index(current_cat_id) if current_cat_id in category_ids else 0
    )

    with st.form(f"edit_restaurant_form_{restaurant_id}"):
        selected_cat = st.selectbox(
            "카테고리 *",
            options=categories,
            index=default_cat_index,
            format_func=lambda cat: str(cat["name"]),
        )
        name = st.text_input(
            "상호명 *",
            value=str(selected_row["name"] or ""),
            max_chars=100,
        )
        address = st.text_input(
            "주소 *",
            value=str(selected_row["address"] or ""),
            max_chars=255,
        )
        col1, col2 = st.columns(2)
        with col1:
            phone = st.text_input(
                "전화번호",
                value=str(selected_row["phone"] or ""),
                max_chars=20,
            )
            signature_menu = st.text_input(
                "대표 메뉴",
                value=str(selected_row["signature_menu"] or ""),
                max_chars=100,
            )
        with col2:
            opening_hours = st.text_input(
                "영업 시간",
                value=str(selected_row["opening_hours"] or ""),
                max_chars=100,
            )
        description = st.text_area(
            "상세 소개",
            value=str(selected_row["description"] or ""),
            max_chars=2000,
        )

        submitted = st.form_submit_button("수정 내용 저장", type="primary")

    if submitted:
        category_id = int(selected_cat["id"]) if selected_cat else None
        errors = validate_restaurant_data(
            category_id=category_id,
            name=name,
            address=address,
            phone=phone,
            signature_menu=signature_menu,
            opening_hours=opening_hours,
            description=description,
        )
        if errors:
            for err in errors:
                st.error(err)
            return

        try:
            affected = update_restaurant(
                restaurant_id=restaurant_id,
                category_id=int(category_id),  # type: ignore[arg-type]
                name=name,
                address=address,
                phone=phone,
                signature_menu=signature_menu,
                opening_hours=opening_hours,
                description=description,
            )
            if affected > 0:
                st.session_state["update_done_msg"] = (
                    f"`{name.strip()}` 정보가 수정되었습니다."
                )
                st.rerun()
            else:
                st.info("변경된 내용이 없거나 대상 맛집을 찾을 수 없습니다.")
        except pymysql.Error as exc:
            st.error(f"맛집 수정 중 데이터베이스 오류가 발생했습니다: {exc}")


def _render_delete_tab(all_restaurants: list[dict[str, Any]]) -> None:
    st.subheader("맛집 삭제")

    if not all_restaurants:
        st.info("삭제할 수 있는 등록된 맛집이 없습니다.")
        return

    selected_row = st.selectbox(
        "삭제할 맛집을 선택하세요",
        options=all_restaurants,
        format_func=lambda row: f"[ID {row['id']}] {row['name']} ({row['category_name']})",
        key="delete_restaurant_select",
    )
    if selected_row is None:
        return

    target_id = int(selected_row["id"])
    review_count = int(selected_row["review_count"])

    with st.container(border=True):
        st.markdown(f"**상호명**: {selected_row['name']}")
        st.markdown(f"**카테고리**: {selected_row['category_name']}")
        st.markdown(f"**주소**: {selected_row['address']}")
        st.markdown(f"**연결된 리뷰 수**: {review_count}건")

    if st.session_state.get("pending_delete_id") != target_id:
        if st.button("삭제 요청", type="secondary", key=f"request_del_{target_id}"):
            st.session_state["pending_delete_id"] = target_id
            st.rerun()
    else:
        st.warning(
            f"정말로 **{selected_row['name']}**을(를) 삭제하시겠습니까? "
            f"연결된 리뷰 **{review_count}건**도 함께 삭제되며 복구할 수 없습니다."
        )
        confirm_col, cancel_col = st.columns([1, 1])
        with confirm_col:
            if st.button(
                "예, 영구 삭제합니다",
                type="primary",
                use_container_width=True,
                key=f"confirm_del_{target_id}",
            ):
                try:
                    deleted = delete_restaurant(target_id)
                    st.session_state.pop("pending_delete_id", None)
                    if deleted > 0:
                        st.session_state["delete_done_msg"] = (
                            f"`{selected_row['name']}` 맛집이 삭제되었습니다."
                        )
                    else:
                        st.warning("이미 삭제되었거나 대상 맛집을 찾을 수 없습니다.")
                    st.rerun()
                except pymysql.Error as exc:
                    st.error(f"맛집 삭제 중 오류가 발생했습니다: {exc}")
        with cancel_col:
            if st.button(
                "취소",
                use_container_width=True,
                key=f"cancel_del_{target_id}",
            ):
                st.session_state.pop("pending_delete_id", None)
                st.rerun()

    if "delete_done_msg" in st.session_state:
        st.success(st.session_state.pop("delete_done_msg"))


if __name__ == "__main__":
    main()
