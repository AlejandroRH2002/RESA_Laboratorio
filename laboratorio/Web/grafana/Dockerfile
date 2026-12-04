FROM grafana/grafana:13.2.2
USER root
RUN mkdir -p /opt/grafana-plugins && grafana cli --pluginsDir /opt/grafana-plugins plugins install yesoreyeram-infinity-datasource 3.8.0
ENV GF_PATHS_PLUGINS=/opt/grafana-plugins
COPY --chown=472:0 panel /opt/grafana-plugins/ospf-network-panel
COPY provisioning /etc/grafana/provisioning
COPY dashboards /etc/grafana/dashboards
USER 472
