FROM neo4j:5.26

# 启用当前镜像 labs 目录中自带的 APOC Core，版本与 Neo4j 基础镜像匹配。
RUN cp /var/lib/neo4j/labs/apoc-*-core.jar /var/lib/neo4j/plugins/ \
    && chown neo4j:neo4j /var/lib/neo4j/plugins/apoc-*-core.jar
