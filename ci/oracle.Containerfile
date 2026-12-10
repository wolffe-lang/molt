FROM docker.io/library/ubuntu:24.04@sha256:534baea6a22c03a63003dbc8dbe78fe34bc0d7e595d9a9dc9834884ff530eb55
# Every package is Ubuntu's as its snapshot archive stood at 20261024T000000Z, so
# the image, and with it the oracle's libc (molt-oracle.toml glibc_line), cannot
# move with the live archive. That snapshot resolves the same package closure the
# oracle's pins were measured and verified with.
# The image fetches nothing: it is built with no network. Every .deb it installs
# is a file of ci/oracle-inputs.lock, which names each by its size and SHA512
# from Ubuntu's signed Packages index for that snapshot; ci/oracle-image has
# ci/oracle-inputs fetch them into ci/inputs/debs/ first (the Actions cache, the
# archive's pool, Launchpad's librarian or the snapshot), and no other bytes are
# taken. The list of packages asked for was: build-essential binutils clang lld
# ca-certificates curl git gnupg info python3 texinfo time xz-utils.
ARG BUILD_CPUS=0
COPY inputs/debs/ /pins/debs/
RUN taskset -c "$BUILD_CPUS" sh -ec ' \
  export DEBIAN_FRONTEND=noninteractive; \
  apt-get install -y --no-install-recommends /pins/debs/*.deb; \
  dpkg-query -W | tr "\t" "=" | sort > /opt/oracle-packages.txt; \
  rm -rf /var/lib/apt/lists/* /pins'
ENV LC_ALL=C CARGO_INCREMENTAL=0
WORKDIR /work
