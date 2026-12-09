-- 제주 맛집 관리 웹 응용시스템 데이터베이스 스키마
-- 대상 DBMS: TiDB Cloud (MySQL 8.0 호환)
-- 정규화 수준: 제3정규형 (3NF)

CREATE DATABASE IF NOT EXISTS jeju_matjip
  DEFAULT CHARACTER SET utf8mb4
  DEFAULT COLLATE utf8mb4_unicode_ci;

USE jeju_matjip;

-- 1. 카테고리 테이블
CREATE TABLE IF NOT EXISTS categories (
    id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '카테고리 고유 ID (PK)',
    name        VARCHAR(50)     NOT NULL COMMENT '카테고리명 (중복 불가)',
    description VARCHAR(255)    NULL     COMMENT '카테고리 설명',
    created_at  TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '생성 일시',
    PRIMARY KEY (id),
    UNIQUE KEY uk_categories_name (name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='맛집 카테고리';

-- 2. 맛집 테이블
CREATE TABLE IF NOT EXISTS restaurants (
    id             BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '맛집 고유 ID (PK)',
    category_id    BIGINT UNSIGNED NOT NULL COMMENT '카테고리 ID (FK -> categories.id)',
    name           VARCHAR(100)    NOT NULL COMMENT '상호명',
    address        VARCHAR(255)    NOT NULL COMMENT '도로명 또는 지번 주소',
    phone          VARCHAR(20)     NULL     COMMENT '전화번호',
    signature_menu VARCHAR(100)    NULL     COMMENT '대표 메뉴',
    opening_hours  VARCHAR(100)    NULL     COMMENT '영업 시간',
    description    TEXT            NULL     COMMENT '맛집 상세 소개',
    created_at     TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '등록 일시',
    updated_at     TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '수정 일시',
    PRIMARY KEY (id),
    INDEX idx_restaurants_category_id (category_id),
    INDEX idx_restaurants_name (name),
    CONSTRAINT fk_restaurants_category
        FOREIGN KEY (category_id) REFERENCES categories (id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='제주 맛집 정보';

-- 3. 리뷰 테이블
CREATE TABLE IF NOT EXISTS reviews (
    id            BIGINT UNSIGNED  NOT NULL AUTO_INCREMENT COMMENT '리뷰 고유 ID (PK)',
    restaurant_id BIGINT UNSIGNED  NOT NULL COMMENT '맛집 ID (FK -> restaurants.id)',
    author_name   VARCHAR(50)      NOT NULL COMMENT '작성자 닉네임',
    rating        TINYINT UNSIGNED NOT NULL COMMENT '평점 (1~5)',
    content       TEXT             NOT NULL COMMENT '리뷰 내용',
    visited_at    DATE             NULL     COMMENT '방문 일자',
    created_at    TIMESTAMP        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '작성 일시',
    PRIMARY KEY (id),
    INDEX idx_reviews_restaurant_id (restaurant_id),
    INDEX idx_reviews_rating (rating),
    CONSTRAINT chk_reviews_rating
        CHECK (rating BETWEEN 1 AND 5),
    CONSTRAINT fk_reviews_restaurant
        FOREIGN KEY (restaurant_id) REFERENCES restaurants (id)
        ON UPDATE CASCADE
        ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='맛집 리뷰';
