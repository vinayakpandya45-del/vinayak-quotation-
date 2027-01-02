
import os
import logging

import psycopg2
from psycopg2.extras import Json

from face_engine import extract_face_embeddings


logger = logging.getLogger(__name__)


def get_face_db_connection():
    """Connect to the existing PostgreSQL database."""

    database_url = os.environ.get("DATABASE_URL")

    if not database_url:
        raise RuntimeError("DATABASE_URL is not configured.")

    return psycopg2.connect(database_url)


def init_face_database():
    """Create the face embeddings table and indexes."""

    connection = get_face_db_connection()

    try:
        with connection:
            with connection.cursor() as cursor:

                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS face_embeddings (
                        id BIGSERIAL PRIMARY KEY,
                        gallery_token TEXT NOT NULL,
                        photo_id TEXT NOT NULL,
                        embedding JSONB NOT NULL
                    )
                """)

                cursor.execute("""
                    CREATE INDEX IF NOT EXISTS
                    idx_face_embeddings_gallery
                    ON face_embeddings (gallery_token)
                """)

                cursor.execute("""
                    CREATE INDEX IF NOT EXISTS
                    idx_face_embeddings_photo
                    ON face_embeddings (gallery_token, photo_id)
                """)

    finally:
        connection.close()


def save_photo_faces(gallery_token, photo_id, image_bytes):
    """Extract and save every detected face for one event photo."""

    embeddings = extract_face_embeddings(image_bytes)

    if not embeddings:
        return 0

    connection = get_face_db_connection()

    try:
        with connection:
            with connection.cursor() as cursor:

                cursor.execute("""
                    DELETE FROM face_embeddings
                    WHERE gallery_token = %s
                    AND photo_id = %s
                """, (gallery_token, photo_id))

                for embedding in embeddings:

                    cursor.execute("""
                        INSERT INTO face_embeddings
                        (gallery_token, photo_id, embedding)
                        VALUES (%s, %s, %s)
                    """, (
                        gallery_token,
                        photo_id,
                        Json(embedding)
                    ))

        return len(embeddings)

    finally:
        connection.close()


def get_gallery_faces(gallery_token):
    """Fetch only embeddings belonging to the requested event."""

    connection = get_face_db_connection()

    try:
        with connection.cursor() as cursor:

            cursor.execute("""
                SELECT photo_id, embedding
                FROM face_embeddings
                WHERE gallery_token = %s
            """, (gallery_token,))

            rows = cursor.fetchall()

        return [
            {
                "photo_id": row[0],
                "embedding": row[1]
            }
            for row in rows
        ]

    finally:
        connection.close()


def delete_photo_faces(gallery_token, photo_id):
    """Delete all face records for one photo."""

    connection = get_face_db_connection()

    try:
        with connection:
            with connection.cursor() as cursor:

                cursor.execute("""
                    DELETE FROM face_embeddings
                    WHERE gallery_token = %s
                    AND photo_id = %s
                """, (gallery_token, photo_id))

    finally:
        connection.close()


def delete_gallery_faces(gallery_token):
    """Delete all face records belonging to an event."""

    connection = get_face_db_connection()

    try:
        with connection:
            with connection.cursor() as cursor:

                cursor.execute("""
                    DELETE FROM face_embeddings
                    WHERE gallery_token = %s
                """, (gallery_token,))

    finally:
        connection.close()
