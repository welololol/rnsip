import socket
import ipaddress

from .const import *

def filter_ip_based_on_settings(connection_type, settings):
    host_string = connection_type.host.hostname
    host_type = connection_type.host.atyp

    if not connection_type.host.valid_for_connect():
        return None, None, None

    ip_addr_v4 = None
    ip_addr_v6 = None
    hostname = None
    if host_type == ATYP_IPV4:
        ip_addr_v4 = ipaddress.IPv4Address(host_string).compressed
    elif host_type == ATYP_IPV6:
        ip_addr_v6 = ipaddress.IPv6Address(host_string).compressed
    elif host_type == ATYP_DOMAINNAME:
        hostname = host_string
        if settings._dns_lookup:  ## this would be if you want DNS
            ip_addr_v4, ip_addr_v6 = convert_to_ip_string(
                hostname, connection_type.port
            )
    else:
        # we don't accept ranges or anything
        return None, None, None

    print(ip_addr_v4, ip_addr_v6, hostname)
    last_hit_filter = None
    last_hit_filter_number = None
    filters = settings.filters

    print("filters", filters)
    for i, filter in enumerate(filters):
        print(i,filter)
        if filter.is_hit(
            ip_addr_v4, ip_addr_v6, hostname, connection_type.port, connection_type.type
        ):
            last_hit_filter = filter
            last_hit_filter_number = i

    print(last_hit_filter)
    if last_hit_filter == None:
        return None, None, None

    if last_hit_filter.inverse == True:
        return None, None, None

    choke = settings._filter_chokes[last_hit_filter_number]

    return (
        ip_addr_v4 or ip_addr_v6 or hostname,
        choke,
        last_hit_filter_number,
    )
    # nothing is acceptable, return nil.


def convert_to_ip_string(host, port):
    ipv4 = None
    ipv6 = None
    try:
        ipv4_info = socket.getaddrinfo(
            host, port, socket.AF_INET
        )[
            0
        ]  # we could loop through these, but nah, just pick the first ip and go with it for now
        ipv4 = ipv4_info[4][0]
    except socket.gaierror:
        pass
    try:
        ipv6_info = socket.getaddrinfo(
            host, port, socket.AF_INET6
        )[
            0
        ]  # we could loop through these, but nah, just pick the first ip and go with it for now
        ipv6 = ipv6_info[4][0]
    except socket.gaierror:
        pass

    return ipv4, ipv6
