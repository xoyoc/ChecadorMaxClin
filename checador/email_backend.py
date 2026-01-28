"""
Custom SMTP Email Backend for SendGrid
Fixes connection issues with Django's default SMTP backend
"""
from django.core.mail.backends.smtp import EmailBackend as DjangoSMTPBackend
import smtplib
import ssl


class SendGridEmailBackend(DjangoSMTPBackend):
    """
    Custom SMTP backend that works around connection issues with SendGrid.
    Uses a fresh connection for each send operation.
    """
    
    def open(self):
        """
        Ensure a fresh connection to the SMTP server.
        """
        if self.connection:
            # Already have a connection, use it
            return False
        
        connection_params = {
            'timeout': self.timeout,
        }
        
        try:
            if self.use_ssl:
                # Use SMTP_SSL for port 465
                self.connection = smtplib.SMTP_SSL(
                    self.host, 
                    self.port,
                    **connection_params
                )
            else:
                # Use SMTP for port 587 or 2525
                self.connection = smtplib.SMTP(
                    self.host,
                    self.port,
                    **connection_params
                )
                
                # Set debug level if needed
                self.connection.set_debuglevel(0)
                
                # Say hello
                self.connection.ehlo()
                
                # Start TLS if required
                if self.use_tls:
                    self.connection.starttls()
                    self.connection.ehlo()
            
            # Login to the SMTP server
            if self.username and self.password:
                self.connection.login(self.username, self.password)
                
            return True
            
        except Exception as e:
            if not self.fail_silently:
                raise
            return False
    
    def close(self):
        """Close the connection to the SMTP server."""
        if self.connection is None:
            return
        try:
            try:
                self.connection.quit()
            except (smtplib.SMTPServerDisconnected, ConnectionResetError):
                # If already disconnected, just close
                self.connection.close()
        except Exception:
            if self.fail_silently:
                return
            raise
        finally:
            self.connection = None
