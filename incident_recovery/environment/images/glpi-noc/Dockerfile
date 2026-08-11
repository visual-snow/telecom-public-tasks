# Seeded state is baked into the image (not host-mounted) so /var/glpi stays
# writable at runtime and `down -v` resets the world to golden.
FROM glpi/glpi:10.0.26
ENV GLPI_SKIP_AUTOINSTALL=true GLPI_SKIP_AUTOUPDATE=true
COPY --chown=www-data:www-data seed/glpi/runtime/config/ /var/glpi/config/
COPY --chown=www-data:www-data seed/glpi/runtime/files/ /var/glpi/files/
