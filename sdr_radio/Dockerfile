ARG BUILD_FROM
FROM ${BUILD_FROM}

RUN apk add --no-cache python3 rtl-sdr ffmpeg

WORKDIR /opt/sdr
COPY app /opt/sdr/app
COPY run.sh /run.sh
RUN chmod a+x /run.sh

CMD ["/run.sh"]
