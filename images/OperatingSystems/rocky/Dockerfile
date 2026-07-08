FROM rockylinux:9

RUN dnf install -y openssh-server sudo shadow-utils && \
    dnf clean all && \
    mkdir -p /var/run/sshd && \
    echo "root:root" | chpasswd && \
    ssh-keygen -A && \
    if grep -q '^#\?PermitRootLogin' /etc/ssh/sshd_config; then \
        sed -i 's/^#\?PermitRootLogin.*/PermitRootLogin yes/' /etc/ssh/sshd_config; \
    else \
        echo 'PermitRootLogin yes' >> /etc/ssh/sshd_config; \
    fi && \
    if grep -q '^#\?PasswordAuthentication' /etc/ssh/sshd_config; then \
        sed -i 's/^#\?PasswordAuthentication.*/PasswordAuthentication yes/' /etc/ssh/sshd_config; \
    else \
        echo 'PasswordAuthentication yes' >> /etc/ssh/sshd_config; \
    fi

EXPOSE 22

CMD ["/usr/sbin/sshd", "-D"]
