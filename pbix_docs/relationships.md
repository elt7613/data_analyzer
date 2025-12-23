# Relationships

- **Order_dim.OrderDate** --(M:1, active=1)--> **None.None**
- **Amazon_fact.ProductID** --(M:1, active=1)--> **Product_dim.ProductID**
- **Order_dim.OrderID** --(1:1, active=1)--> **Amazon_fact.OrderID**
- **Amazon_fact.StateId** --(M:1, active=1)--> **State_dim.StateId**
- **Amazon_fact.CustomerID** --(M:1, active=1)--> **Customer_dim.CustomerID**
- **Amazon_fact.SellerID** --(M:1, active=1)--> **Seller_dim.SellerID**
