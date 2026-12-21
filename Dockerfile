FROM python:3.11-slim

# The fonts are metric twins of Calibri, Cambria, Arial, Times New Roman and Courier New:
# without them LibreOffice draws those (the fonts of most Word and PowerPoint files) with a wider
# stand-in, so a PDF made here broke its lines and pages differently from the original.
RUN apt-get update && apt-get install -y --no-install-recommends \
    libreoffice \
    poppler-utils \
    tesseract-ocr \
    ffmpeg \
    fonts-crosextra-carlito \
    fonts-crosextra-caladea \
    fonts-liberation \
    && rm -rf /var/lib/apt/lists/*

# 6.4: fonts for the files that are NOT written in those five. Until now every other font (Aptos, the font of new Word
# files; Calibri Light, Georgia, Verdana, Garamond and the rest) was drawn in the wide DejaVu Sans, and Chinese, Hindi, Amharic,
# Thai and emoji came out as empty boxes. office-fonts.conf says which free font stands in for which.
# One package at a time, and a package this Debian does not have is passed over: fonts must never stop the server's build.
RUN apt-get update && for p in fonts-opensymbol fonts-dejavu-core fonts-liberation-sans-narrow fonts-urw-base35 \
    fonts-noto-core fonts-wqy-microhei fonts-noto-color-emoji fonts-comic-neue fonts-inconsolata \
    fonts-open-sans; do \
      apt-get install -y --no-install-recommends "$p" || echo "6.4: no font package $p here; the server goes on without it"; \
    done; rm -rf /var/lib/apt/lists/*
COPY office-fonts.conf /etc/fonts/conf.d/50-office-fonts.conf
RUN fc-cache -f

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Every Python file in the repository, so adding a module can never break
# the build by being missing from this list.
# 3.15: and the JSON files (songs.json: the songs for Study music, edit it to change them)
COPY *.py *.json ./
COPY handout ./handout

# 7.0: the server and every helper program it starts (LibreOffice, ffmpeg, the readers) run as an ordinary user, not
# as root, and the server's own files are not theirs to change: a file that managed to take over a helper could then
# alter nothing of the server. Everything written while it runs goes to /tmp and to this user's own folder.
# (The Python files are compiled now, because that user cannot write beside them later.)
RUN python -m compileall -q /app \
    && useradd --uid 10001 --create-home --home-dir /home/app --shell /usr/sbin/nologin app
ENV HOME=/home/app
# 7.9 (a crowd must not bring it down): glibc's memory allocator, told to give memory back. With 32 threads each keeping
# its own pool, the big blocks that hashing a password needs (32 MB each, scrypt) stayed with the process after use: a crowd
# of sign-ins grew each server process from 180 MB to 600 MB and the 512 MB instance was stopped for memory (measured
# 5 Dec 2026 with made-up people; with these three settings the processes stayed at 180 MB).
ENV MALLOC_ARENA_MAX=2 MALLOC_MMAP_THRESHOLD_=131072 MALLOC_TRIM_THRESHOLD_=131072
USER app

EXPOSE 8000
# gthread + threads instead of just adding more sync workers: this box is
# 0.5 CPU / 512MB, and each LibreOffice conversion alone can use 150-300MB,
# so spawning more full worker PROCESSES risks the OS OOM-killing the
# container under concurrent load. Threads share one process's memory, so
# 2 workers x 4 threads gives up to 8 requests in flight at roughly the
# same baseline memory as the old 2-process/no-thread setup — a slow
# conversion occupies one thread (subprocess calls release the GIL while
# waiting on the OS), not the whole worker, so quick requests (auth, chat,
# status checks) don't queue behind someone else's file conversion.
# 3.4: 6 threads per worker (12 requests in flight): meetings add many quick requests (joining, the waiting room),
# which shouldn't wait behind Remy's longer answers. LibreOffice itself runs one conversion at a time
# (SOFFICE_AT_ONCE, in converters.py), so more threads don't mean more memory for conversions.
# 7.9 (a crowd must not bring it down): more threads, since most requests wait on the AI or on another service rather
# than work (the long ones take turns in app.py, so threads are always left for signing in and quick requests); each
# process is renewed now and then (memory), letting its last answers finish first: rarely (after 20,000 or so requests), since
# a process starting again takes the half processor for some seconds, and a crowd felt every renewal as a pause.
CMD gunicorn --bind 0.0.0.0:${PORT:-8000} --timeout 240 --graceful-timeout 240 --workers ${GUNICORN_WORKERS:-2} \
    --worker-class gthread --threads ${GUNICORN_THREADS:-16} --max-requests 20000 --max-requests-jitter 5000 \
    --worker-tmp-dir /dev/shm app:app
