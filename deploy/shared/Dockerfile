FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt && mkdir /state && chown 10001:10001 /state && chmod 700 /state
COPY protocol2proof/*.py ./protocol2proof/
COPY protocol2proof/shared_web/index.html protocol2proof/shared_web/shared.css protocol2proof/shared_web/shared.js ./protocol2proof/shared_web/
COPY protocol2proof/fixtures/workbook/registration.json protocol2proof/fixtures/workbook/form_dictionary.json protocol2proof/fixtures/workbook/vendor_registry.json protocol2proof/fixtures/workbook/mapping_spec.json protocol2proof/fixtures/workbook/standards.json protocol2proof/fixtures/workbook/terminology.json protocol2proof/fixtures/workbook/rules.json protocol2proof/fixtures/workbook/define_xsd_pins.json ./protocol2proof/fixtures/workbook/
COPY web/*.js web/*.css web/*.html ./web/
USER 10001:10001
ENTRYPOINT ["python","-m","protocol2proof.shared_workbench","--state-dir","/state"]
CMD ["serve","--cert","/tls/localhost.crt","--key","/tls/localhost.key"]
