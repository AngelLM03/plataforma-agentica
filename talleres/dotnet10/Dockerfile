# Aquí se compila y prueba LM-Dev. Los paquetes se descargan al construir la imagen, porque el
# taller no tiene red. Un paquete nuevo se agrega aquí, por PR.
FROM mcr.microsoft.com/dotnet/sdk:10.0

ENV DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1 MSBUILDDISABLENODEREUSE=1

WORKDIR /semilla
RUN export NUGET_PACKAGES=/paquetes \
 && dotnet new xunit -n Pruebas --no-restore \
 && dotnet new web -n Api --no-restore \
 && dotnet add Pruebas package Microsoft.AspNetCore.Mvc.Testing --no-restore --version '10.0.*' \
 && dotnet restore Api \
 && dotnet restore Pruebas \
 && mkdir /fuente \
 && find /paquetes -name '*.nupkg' -exec cp {} /fuente/ \; \
 && chmod -R a+rX /paquetes /fuente

# Los paquetes se leen de la imagen y ninguna restauración busca en internet.
ENV RestoreSources=/fuente NUGET_FALLBACK_PACKAGES=/paquetes NUGET_PACKAGES=/tmp/paquetes

# Comprueba sin red que un proyecto nuevo compila y pasa. Si no, la imagen no se construye.
RUN --network=none dotnet test Pruebas
WORKDIR /
