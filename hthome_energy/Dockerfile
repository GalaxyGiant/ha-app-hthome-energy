ARG BUILD_FROM
FROM $BUILD_FROM

ENV PYTHONUNBUFFERED=1 \
    TZ=Asia/Seoul

WORKDIR /usr/src/app

RUN apk add --no-cache tzdata gcc musl-dev

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && apk del gcc musl-dev

COPY app ./app
COPY run.sh /run.sh
RUN chmod a+x /run.sh

CMD [ "/run.sh" ]
