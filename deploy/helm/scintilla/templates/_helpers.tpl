{{- define "scintilla.name" -}}
{{- .Chart.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "scintilla.fullname" -}}
{{- printf "%s-%s" .Release.Name .Chart.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "scintilla.labels" -}}
app.kubernetes.io/name: {{ include "scintilla.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version }}
{{- end -}}

{{- define "scintilla.selectorLabels" -}}
app.kubernetes.io/name: {{ include "scintilla.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}

{{- define "scintilla.image" -}}
{{- if .Values.image.digest -}}
{{ .Values.image.repository }}@{{ .Values.image.digest }}
{{- else -}}
{{ .Values.image.repository }}:{{ .Values.image.tag }}
{{- end -}}
{{- end -}}

{{/* Hardened pod and container security, shared by the server and the migration Job. */}}
{{- define "scintilla.podSecurityContext" -}}
runAsNonRoot: true
runAsUser: 10001
runAsGroup: 10001
fsGroup: 10001
seccompProfile:
  type: RuntimeDefault
{{- end -}}

{{- define "scintilla.containerSecurityContext" -}}
allowPrivilegeEscalation: false
readOnlyRootFilesystem: true
privileged: false
capabilities:
  drop: ["ALL"]
{{- end -}}

{{- define "scintilla.profileVolumeMount" -}}
{{- if .Values.regionalProfile.configMap }}
- name: regional-profile
  mountPath: /etc/scintilla/profile
  readOnly: true
{{- end }}
{{- end -}}

{{- define "scintilla.profileVolume" -}}
{{- if .Values.regionalProfile.configMap }}
- name: regional-profile
  configMap:
    name: {{ .Values.regionalProfile.configMap }}
{{- end }}
{{- end -}}

{{- define "scintilla.env" -}}
- name: SCINTILLA_ENV
  value: {{ .Values.config.env | quote }}
- name: SCINTILLA_HOST
  value: "0.0.0.0"
- name: SCINTILLA_PORT
  value: {{ .Values.service.port | quote }}
- name: SCINTILLA_PUBLIC_URL
  value: {{ .Values.config.publicUrl | quote }}
- name: SCINTILLA_ALLOWED_HOSTS
  value: {{ .Values.config.allowedHosts | toJson | quote }}
- name: SCINTILLA_ALLOWED_ORIGINS
  value: {{ .Values.config.allowedOrigins | toJson | quote }}
- name: SCINTILLA_AUTH__ISSUER
  value: {{ .Values.config.auth.issuer | quote }}
- name: SCINTILLA_AUTH__JWKS_URI
  value: {{ .Values.config.auth.jwksUri | quote }}
- name: SCINTILLA_AUTH__ALGORITHM
  value: {{ .Values.config.auth.algorithm | quote }}
- name: SCINTILLA_AUTH__ROLE_MAPPING
  value: {{ .Values.config.auth.roleMapping | quote }}
- name: SCINTILLA_FHIR__BASE_URL
  value: {{ .Values.config.fhir.baseUrl | quote }}
- name: SCINTILLA_FHIR__SOURCE_NAME
  value: {{ .Values.config.fhir.sourceName | quote }}
- name: SCINTILLA_FHIR__AUTH_MODE
  value: {{ .Values.config.fhir.authMode | quote }}
- name: SCINTILLA_FHIR__TOKEN_URL
  value: {{ .Values.config.fhir.tokenUrl | quote }}
- name: SCINTILLA_FHIR__SCOPE
  value: {{ .Values.config.fhir.scope | quote }}
- name: SCINTILLA_FHIR__CLIENT_ID
  value: {{ .Values.config.fhir.clientId | quote }}
- name: SCINTILLA_FHIR__KEY_ID
  value: {{ .Values.config.fhir.keyId | quote }}
- name: SCINTILLA_FHIR__SIGNING_ALGORITHM
  value: {{ .Values.config.fhir.signingAlgorithm | quote }}
{{- with .Values.config.cql.baseUrl }}
- name: SCINTILLA_CQL__BASE_URL
  value: {{ . | quote }}
{{- end }}
- name: SCINTILLA_CQL__TIMEOUT_S
  value: {{ .Values.config.cql.timeoutS | quote }}
{{- if .Values.regionalProfile.configMap }}
- name: SCINTILLA_PROFILE__PATH
  value: /etc/scintilla/profile/{{ .Values.regionalProfile.key }}
{{- end }}
- name: SCINTILLA_CONSENT__MODE
  value: {{ .Values.config.consent.mode | quote }}
- name: SCINTILLA_CONSENT__CONSULTATION_SYSTEM
  value: {{ .Values.config.consent.consultationSystem | quote }}
- name: SCINTILLA_CONSENT__CONSULTATION_CODE
  value: {{ .Values.config.consent.consultationCode | quote }}
- name: SCINTILLA_DEID__KEY_VERSION
  value: {{ .Values.config.deid.keyVersion | quote }}
- name: SCINTILLA_DEID__SMALL_CELL_THRESHOLD
  value: {{ .Values.config.deid.smallCellThreshold | quote }}
- name: SCINTILLA_LIMITS__REQUESTS_PER_SECOND
  value: {{ .Values.config.limits.requestsPerSecond | quote }}
- name: SCINTILLA_LIMITS__BURST
  value: {{ .Values.config.limits.burst | quote }}
- name: SCINTILLA_LIMITS__MAX_RESPONSE_BYTES
  value: {{ .Values.config.limits.maxResponseBytes | quote }}
{{- end -}}
