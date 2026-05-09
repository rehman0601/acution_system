from sqlalchemy import Column, Integer, String, Float, ForeignKey, DateTime
from sqlalchemy.orm import relationship
import uuid
import datetime
from database import Base

class User(Base):
    __tablename__ = "users"
    
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()), index=True)
    name = Column(String)
    email = Column(String, unique=True, index=True)
    
    bids = relationship("Bid", back_populates="user")

class Auction(Base):
    __tablename__ = "auctions"
    
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()), index=True)
    title = Column(String)
    base_price = Column(Float)
    start_time = Column(DateTime, default=datetime.datetime.utcnow)
    end_time = Column(DateTime)
    status = Column(String, default="PENDING") # PENDING, ACTIVE, CLOSED
    winning_bid_amount = Column(Float, nullable=True)
    winner_id = Column(String, ForeignKey("users.id"), nullable=True)
    
    bids = relationship("Bid", back_populates="auction")

class Bid(Base):
    __tablename__ = "bids"
    
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()), index=True)
    auction_id = Column(String, ForeignKey("auctions.id"))
    user_id = Column(String, ForeignKey("users.id"))
    bid_amount = Column(Float)
    bid_time = Column(DateTime, default=datetime.datetime.utcnow)
    status = Column(String, default="ACCEPTED")
    
    auction = relationship("Auction", back_populates="bids")
    user = relationship("User", back_populates="bids")
