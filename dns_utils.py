import logging
import dns.resolver
import dns.exception
from datetime import datetime
from app import db
from models import DnsRecord

logger = logging.getLogger(__name__)

class DnsChecker:
    """Utility class for checking and validating DNS records for email configuration."""
    
    def __init__(self, domain=None):
        self.domain = domain
    
    def check_mx_records(self, domain=None):
        """Check MX records for a domain."""
        domain = domain or self.domain
        if not domain:
            raise ValueError("Domain not specified")
        
        try:
            answers = dns.resolver.resolve(domain, 'MX')
            
            results = []
            for rdata in answers:
                mx_record = {
                    'preference': rdata.preference,
                    'exchange': str(rdata.exchange),
                    'status': 'valid'
                }
                results.append(mx_record)
            
            # Save or update the MX record in the database
            self._save_dns_record('MX', domain, str(results), len(results) > 0)
            
            return {
                'status': 'success',
                'valid': len(results) > 0,
                'records': results
            }
        
        except dns.exception.DNSException as e:
            logger.error(f"DNS error checking MX records for {domain}: {e}")
            
            # Save the failed check
            self._save_dns_record('MX', domain, str(e), False)
            
            return {
                'status': 'error',
                'valid': False,
                'message': str(e)
            }
    
    def check_spf_record(self, domain=None):
        """Check SPF record for a domain."""
        domain = domain or self.domain
        if not domain:
            raise ValueError("Domain not specified")
        
        try:
            # SPF records are stored as TXT records
            answers = dns.resolver.resolve(domain, 'TXT')
            
            spf_records = []
            for rdata in answers:
                txt_string = ''.join(s.decode() for s in rdata.strings)
                if txt_string.startswith('v=spf1'):
                    spf_records.append({
                        'record': txt_string,
                        'status': 'valid'
                    })
            
            # Save or update the SPF record in the database
            self._save_dns_record('SPF', domain, str(spf_records), len(spf_records) > 0)
            
            return {
                'status': 'success',
                'valid': len(spf_records) > 0,
                'records': spf_records
            }
        
        except dns.exception.DNSException as e:
            logger.error(f"DNS error checking SPF records for {domain}: {e}")
            
            # Save the failed check
            self._save_dns_record('SPF', domain, str(e), False)
            
            return {
                'status': 'error',
                'valid': False,
                'message': str(e)
            }
    
    def check_dkim_record(self, selector='default', domain=None):
        """Check DKIM record for a domain."""
        domain = domain or self.domain
        if not domain:
            raise ValueError("Domain not specified")
        
        dkim_domain = f"{selector}._domainkey.{domain}"
        
        try:
            # DKIM records are stored as TXT records
            answers = dns.resolver.resolve(dkim_domain, 'TXT')
            
            dkim_records = []
            for rdata in answers:
                txt_string = ''.join(s.decode() for s in rdata.strings)
                if txt_string.startswith('v=DKIM1'):
                    dkim_records.append({
                        'record': txt_string,
                        'status': 'valid'
                    })
            
            # Save or update the DKIM record in the database
            self._save_dns_record('DKIM', dkim_domain, str(dkim_records), len(dkim_records) > 0)
            
            return {
                'status': 'success',
                'valid': len(dkim_records) > 0,
                'records': dkim_records
            }
        
        except dns.exception.DNSException as e:
            logger.error(f"DNS error checking DKIM records for {dkim_domain}: {e}")
            
            # Save the failed check
            self._save_dns_record('DKIM', dkim_domain, str(e), False)
            
            return {
                'status': 'error',
                'valid': False,
                'message': str(e)
            }
    
    def check_dmarc_record(self, domain=None):
        """Check DMARC record for a domain."""
        domain = domain or self.domain
        if not domain:
            raise ValueError("Domain not specified")
        
        dmarc_domain = f"_dmarc.{domain}"
        
        try:
            # DMARC records are stored as TXT records
            answers = dns.resolver.resolve(dmarc_domain, 'TXT')
            
            dmarc_records = []
            for rdata in answers:
                txt_string = ''.join(s.decode() for s in rdata.strings)
                if txt_string.startswith('v=DMARC1'):
                    dmarc_records.append({
                        'record': txt_string,
                        'status': 'valid'
                    })
            
            # Save or update the DMARC record in the database
            self._save_dns_record('DMARC', dmarc_domain, str(dmarc_records), len(dmarc_records) > 0)
            
            return {
                'status': 'success',
                'valid': len(dmarc_records) > 0,
                'records': dmarc_records
            }
        
        except dns.exception.DNSException as e:
            logger.error(f"DNS error checking DMARC records for {dmarc_domain}: {e}")
            
            # Save the failed check
            self._save_dns_record('DMARC', dmarc_domain, str(e), False)
            
            return {
                'status': 'error',
                'valid': False,
                'message': str(e)
            }
    
    def check_all_records(self, domain=None):
        """Check all relevant DNS records for email configuration."""
        domain = domain or self.domain
        if not domain:
            raise ValueError("Domain not specified")
        
        results = {
            'mx': self.check_mx_records(domain),
            'spf': self.check_spf_record(domain),
            'dkim': self.check_dkim_record('default', domain),
            'dmarc': self.check_dmarc_record(domain)
        }
        
        return results
    
    def _save_dns_record(self, record_type, record_name, record_value, is_valid):
        """Save or update a DNS record in the database."""
        try:
            # Check if the record already exists
            record = DnsRecord.query.filter_by(
                record_type=record_type,
                record_name=record_name
            ).first()
            
            if record:
                # Update existing record
                record.record_value = record_value
                record.is_valid = is_valid
                record.last_checked = datetime.utcnow()
            else:
                # Create new record
                record = DnsRecord(
                    record_type=record_type,
                    record_name=record_name,
                    record_value=record_value,
                    is_valid=is_valid
                )
                db.session.add(record)
            
            db.session.commit()
            
        except Exception as e:
            db.session.rollback()
            logger.error(f"Failed to save DNS record: {e}")

    def generate_dns_records(self, domain=None, selector='default'):
        """Generate sample DNS records for email configuration."""
        domain = domain or self.domain
        if not domain:
            raise ValueError("Domain not specified")
        
        # Sample SPF record
        spf_record = f"v=spf1 a mx ip4:YOUR_SERVER_IP -all"
        
        # Sample DKIM record (simplified)
        dkim_record = f"v=DKIM1; k=rsa; p=YOUR_PUBLIC_KEY_HERE"
        
        # Sample DMARC record
        dmarc_record = f"v=DMARC1; p=none; sp=none; rua=mailto:dmarc@{domain}; ruf=mailto:dmarc@{domain}; fo=1"
        
        return {
            'spf': {
                'name': domain,
                'type': 'TXT',
                'value': spf_record
            },
            'dkim': {
                'name': f"{selector}._domainkey.{domain}",
                'type': 'TXT',
                'value': dkim_record
            },
            'dmarc': {
                'name': f"_dmarc.{domain}",
                'type': 'TXT',
                'value': dmarc_record
            }
        }
